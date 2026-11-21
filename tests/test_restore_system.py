"""restore_system.py: the configuration from the disk, the pool (Q22), the choice of the backup (A1) and phase A
with its reboot (spec 7.2, 7.3, E.21), on the recordings of the fresh base VM image (fixtures `fresh-*`)."""
import argparse
import json
import os

import helpers
from smartsnap import errors, restore_system

DISK = "/run/media/backup"
POOL = helpers.POOL
STAMP = "20261120T1200"
HOME = DISK + "/bazzite_home/home." + STAMP
NVIDIA = "ostree-image-signed:docker://ghcr.io/ublue-os/bazzite-nvidia-open:stable"
# The fstab line of E.21 with the btrfs UUID of the recorded fresh system (fresh-findmnt-sysroot.txt)
POOL_LINE = "UUID=bc31db78-3db7-4263-a087-d4cf7aaa90d4 /var/mnt/btr_pool btrfs subvolid=5,compress=zstd:1,nofail 0 0"
DEVICE = "/dev/mapper/luks-c9cd284e-09eb-4ba3-9c31-8cf1eee785c6"


class Fresh(helpers.FakeRunner):
    """The fresh system as recorded: the pool is mounted once `mount` ran; `rpm-ostree kargs --append` and `rebase`
    stage a deployment that `rpm-ostree kargs` and `status` then show."""

    def __init__(self, pool_mounted=False, dry_run=False):
        super().__init__([(["findmnt", "-n", "-o", "SOURCE,UUID", "--nofsroot", "/sysroot"], 0,
                           helpers.fixture("fresh-findmnt-sysroot.txt"), ""),
                          (["btrfs", "subvolume", "list", POOL], 0, helpers.fixture("fresh-btrfs-subvolume-list.txt"), ""),
                          (["mkdir", "-p"], 0, "", "")], dry_run=dry_run)
        self.pool_mounted = pool_mounted
        self.kargs = helpers.fixture("fresh-kargs.txt").strip()
        self.staged = None  # the reference of a staged deployment

    def _spawn(self, argv, *, input, text, timeout):
        if argv[:3] == ["findmnt", "-J", "-M"]:
            return (0, helpers.fixture("fresh-findmnt-pool.json"), "") if self.pool_mounted else (1, "", "")
        if argv[0] == "mount":
            self.pool_mounted = True
            return 0, "", ""
        if argv[:2] == ["rpm-ostree", "kargs"]:
            added = [a.split("=", 1)[1] for a in argv[2:] if a.startswith("--append=")]
            if added:
                self.kargs += " " + " ".join(added)
                self.staged = self.staged or NVIDIA
                return 0, "", ""
            return 0, self.kargs + "\n", ""
        if argv[:2] == ["rpm-ostree", "rebase"]:
            self.staged = argv[2]
            return 0, "", ""
        if argv[:3] == ["rpm-ostree", "status", "--json"]:
            status = json.loads(helpers.fixture("fresh-rpm-ostree-status.json"))
            if self.staged:
                booted = next(d for d in status["deployments"] if d.get("booted"))
                status["deployments"].insert(0, dict(booted, booted=False, staged=True,
                                                     **{"container-image-reference": self.staged}))
            return 0, json.dumps(status), ""
        return super()._spawn(argv, input=input, text=text, timeout=timeout)


class RestoreWorld(helpers.World):
    def setUp(self):
        super().setUp()
        self.put("/run/ostree-booted")
        self.put("/etc/fstab", helpers.fixture("fresh-fstab"))
        self.put("/proc/sys/kernel/random/boot_id", "boot-1\n")
        self.put("/proc/cmdline", "BOOT_IMAGE=x " + helpers.fixture("fresh-kargs.txt"))
        self.put(DISK + "/smartsnap/config.toml", 'pool = "/var/mnt/btr_pool"\nuser = "tester"\n')
        self.mkdir(DISK + "/bazzite_var/var." + STAMP)
        self.backup()

    def backup(self, home=HOME, reference=NVIDIA, version="44.20261012.1", kargs=None):
        files = {n: "x\n" for n in helpers.BUNDLE_REQUIRED}
        files["image.json"] = json.dumps({"reference": reference, "version": version, "layered_requested": []})
        files["kargs.txt"] = kargs if kargs is not None else helpers.fixture("rpm-ostree-kargs.txt")
        helpers.write_bundle(self, home, files)

    def restore(self, runner, answers=(True,), date=None):
        answers = list(answers)
        asked = []

        def ask(question):
            asked.append(question)
            return answers.pop(0) if answers else False
        ctx = self.make_ctx(runner)
        out = helpers.call(restore_system.cmd_restore_system, ctx, argparse.Namespace(backup_root=DISK, date=date),
                           ask=ask)
        return out, asked

    def state(self):
        return json.loads(self.read(POOL + "/.smartsnap-restore/state.json"))


class DiskAndPoolTests(RestoreWorld):
    def test_without_the_configuration_on_the_disk_nothing_happens(self):
        runner = Fresh()
        os.remove(self.path(DISK + "/smartsnap/config.toml"))
        out, _ = self.restore(runner)
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("not a backup disk written by `smartsnap send`", str(out.code))
        self.assertEqual(runner.mutating_calls(), [])

    def test_the_pool_is_mounted_and_its_fstab_line_added_keeping_the_old_file(self):
        runner = Fresh()
        out, asked = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertIn(["mkdir", "-p", POOL], runner.mutating_calls())
        self.assertIn(["mount", "-o", "subvolid=5", DEVICE, POOL], runner.mutating_calls())
        self.assertEqual(self.read("/etc/fstab"), helpers.fixture("fresh-fstab") + POOL_LINE + "\n")
        self.assertEqual(self.read("/etc/fstab.before-restore.20261115T100000"), helpers.fixture("fresh-fstab"))
        self.assertIn(POOL_LINE, out.out)

    def test_declining_the_pool_changes_nothing(self):
        runner = Fresh()
        out, _ = self.restore(runner, answers=(False,))
        self.assertIsInstance(out.code, errors.Declined)
        self.assertEqual(runner.mutating_calls(), [])
        self.assertEqual(self.read("/etc/fstab"), helpers.fixture("fresh-fstab"))

    def test_a_pool_line_for_another_file_system_stops_the_run(self):
        self.put("/etc/fstab", helpers.fixture("fresh-fstab") + "UUID=other /var/mnt/btr_pool btrfs subvolid=5 0 0\n")
        runner = Fresh()
        out, _ = self.restore(runner)
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("UUID=other", str(out.code))
        self.assertEqual(runner.mutating_calls(), [])

    def test_a_dry_run_shows_the_pool_and_changes_nothing(self):
        runner = Fresh(dry_run=True)
        out, asked = self.restore(runner)
        self.assertEqual(out.code, 0)
        self.assertIn(POOL_LINE, out.out)
        self.assertEqual((asked, runner.mutating_calls()), ([], []))
        self.assertEqual(self.read("/etc/fstab"), helpers.fixture("fresh-fstab"))

    def test_a_damaged_bundle_stops_before_anything_else(self):
        self.put("/etc/fstab", helpers.fixture("fresh-fstab") + POOL_LINE + "\n")
        self.put(HOME + "/.smartsnap/capture/kargs.txt", "changed\n")
        runner = Fresh(pool_mounted=True)
        out, _ = self.restore(runner)
        self.assertIsInstance(out.code, errors.VerificationError)
        self.assertEqual(runner.mutating_calls(), [])
        self.assertFalse(self.exists(POOL + "/.smartsnap-restore"))


class PhaseATests(RestoreWorld):
    def setUp(self):
        super().setUp()
        self.put("/etc/fstab", helpers.fixture("fresh-fstab") + POOL_LINE + "\n")

    def test_the_recorded_arguments_of_the_host_add_nothing_on_a_fresh_system(self):
        # host recording against the fresh one: only ostree, rd.luks.uuid and root differ, all bound to an installation
        out, asked = self.restore(Fresh(pool_mounted=True))
        self.assertEqual(out.code, 0, out)
        self.assertEqual(asked, [])
        self.assertEqual(self.state()["steps"]["A6"]["skipped"], "nothing staged")
        self.assertIn("Phase B is not implemented yet", out.out)

    def test_a_missing_argument_is_added_then_a_reboot_is_asked_for_and_checked(self):
        self.backup(kargs=helpers.fixture("rpm-ostree-kargs.txt").strip() + " mitigations=off\n")
        runner = Fresh(pool_mounted=True)
        out, _ = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertEqual(runner.mutating_calls(), [["rpm-ostree", "kargs", "--append=mitigations=off"]])
        self.assertIn("Reboot now, then run the same command again", out.out)
        self.assertEqual(self.state()["steps"]["A5"]["kargs"], ["mitigations=off"])
        self.assertEqual(self.state()["reboot"], {"after": "A", "boot_id": "boot-1"})

        again = Fresh(pool_mounted=True)
        again.kargs, again.staged = runner.kargs, runner.staged
        out, asked = self.restore(again)
        self.assertIn("still the same boot", out.out)
        self.assertEqual((asked, again.mutating_calls()), ([], []))

        self.put("/proc/sys/kernel/random/boot_id", "boot-2\n")
        self.put("/proc/cmdline", "BOOT_IMAGE=x " + runner.kargs + "\n")
        after = Fresh(pool_mounted=True)
        after.kargs = runner.kargs
        out, _ = self.restore(after)
        self.assertEqual(out.code, 0, out)
        self.assertEqual(after.mutating_calls(), [])
        self.assertIn("verified", self.state()["steps"]["A6"])
        self.assertIn("Phase B is not implemented yet", out.out)

    def test_after_the_reboot_a_missing_argument_is_a_verification_error(self):
        self.backup(kargs=helpers.fixture("rpm-ostree-kargs.txt").strip() + " mitigations=off\n")
        self.restore(Fresh(pool_mounted=True))
        self.put("/proc/sys/kernel/random/boot_id", "boot-2\n")  # /proc/cmdline still without it
        after = Fresh(pool_mounted=True)
        after.kargs += " mitigations=off"
        out, _ = self.restore(after)
        self.assertIsInstance(out.code, errors.VerificationError)
        self.assertIn("mitigations=off", str(out.code))

    def test_another_image_is_refused(self):
        self.backup(reference="ostree-image-signed:docker://ghcr.io/ublue-os/bazzite:stable")
        runner = Fresh(pool_mounted=True)
        out, _ = self.restore(runner)
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("ghcr.io/ublue-os/bazzite,", str(out.code))
        self.assertEqual(runner.mutating_calls(), [])

    def test_another_version_is_a_separate_question_and_rebases_to_its_build_tag(self):
        self.backup(version="44.20261001")
        runner = Fresh(pool_mounted=True)
        out, asked = self.restore(runner, answers=(True, True))
        self.assertEqual(out.code, 0, out)
        self.assertIn("Go back to the version of the backup", asked[0])
        self.assertEqual(runner.mutating_calls(), [["rpm-ostree", "rebase", NVIDIA + "-44.20261001"]])
        self.assertIn("Reboot now", out.out)

    def test_declining_the_older_version_keeps_the_installed_one(self):
        self.backup(version="44.20261001")
        runner = Fresh(pool_mounted=True)
        out, asked = self.restore(runner, answers=(False,))
        self.assertEqual(out.code, 0, out)
        self.assertEqual(len(asked), 1)
        self.assertEqual(runner.mutating_calls(), [])
        self.assertEqual(self.state()["steps"]["A3"]["skipped"], "nothing to do")


class ChoiceTests(RestoreWorld):
    def setUp(self):
        super().setUp()
        self.put("/etc/fstab", helpers.fixture("fresh-fstab") + POOL_LINE + "\n")

    def test_a_home_without_its_var_partner_is_not_chosen(self):
        self.backup(home=DISK + "/bazzite_home/home.20261121T0900")  # newer, but no var.20261121T0900
        out, _ = self.restore(Fresh(pool_mounted=True))
        self.assertEqual(self.state()["backup"]["home"], "home." + STAMP)
        self.assertIn("home.%s" % STAMP, out.out)

    def test_a_savepoint_pair_is_chosen_by_date(self):
        self.backup(home=DISK + "/bazzite_home/home-savepoint.20261118T0800")
        self.mkdir(DISK + "/bazzite_var/var-savepoint.20261118T0800")
        self.restore(Fresh(pool_mounted=True), date="2026-11-18")
        self.assertEqual(self.state()["backup"]["home"], "home-savepoint.20261118T0800")
        self.assertEqual(self.state()["backup"]["var"], "var-savepoint.20261118T0800")
        self.assertEqual(self.state()["backup"]["kind"], "savepoint")

    def test_a_rerun_continues_the_recorded_backup_and_refuses_another_date(self):
        self.backup(home=DISK + "/bazzite_home/home-savepoint.20261118T0800")
        self.mkdir(DISK + "/bazzite_var/var-savepoint.20261118T0800")
        self.restore(Fresh(pool_mounted=True), date="2026-11-18")
        out, _ = self.restore(Fresh(pool_mounted=True))  # no --date: the recorded one, not the newest
        self.assertEqual(out.code, 0, out)
        self.assertIn("home-savepoint.20261118T0800", out.out)
        out, _ = self.restore(Fresh(pool_mounted=True), date="2026-11-20")
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("a restore of 2026-11-18 08:00 is in progress", str(out.code))


class KargsTests(helpers.TestCase):
    def test_arguments_bound_to_an_installation_are_never_added(self):
        self.assertEqual(restore_system.missing_kargs("root=UUID=old rd.luks.uuid=luks-old quiet x=1", "root=UUID=new quiet"),
                         ["x=1"])

    def test_the_tag_of_one_build(self):
        self.assertEqual(restore_system.version_reference(NVIDIA, "44.20261012.1"), NVIDIA + "-44.20261012.1")
