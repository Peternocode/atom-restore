"""restore_system.py: the configuration from the disk, the pool (Q22), the choice of the backup (A1) and phase A
with its reboot (spec 7.2, 7.3, E.21), on the recordings of the fresh base VM image (fixtures `fresh-*`)."""
import argparse
import json
import os
import shutil
import subprocess

import helpers
from unittest import mock

from smartsnap import errors, fstree, restore_system, restore_var

DISK = "/run/media/backup"
POOL = helpers.POOL
STAMP = "20261120T1200"
HOME = DISK + "/bazzite_home/home." + STAMP
NVIDIA = "ostree-image-signed:docker://ghcr.io/ublue-os/bazzite-nvidia-open:stable"
# The fstab line of E.21 with the btrfs UUID of the recorded fresh system (fresh-findmnt-sysroot.txt)
POOL_LINE = "UUID=bc31db78-3db7-4263-a087-d4cf7aaa90d4 /var/mnt/btr_pool btrfs subvolid=5,compress=zstd:1,nofail 0 0"
DEVICE = "/dev/mapper/luks-c9cd284e-09eb-4ba3-9c31-8cf1eee785c6"
DISK_LUKS = "dc7b0513-914e-43a1-8fdc-afabbdac2189"  # the backup disk, when a test puts it on LUKS


UID, GID = os.getuid(), os.getgid()  # the owner of the files the test writes stands for the user `tester`
PASSWD = "root:x:0:0:root:/root:/bin/bash\ntester:x:%d:%d::/home/tester:/bin/bash\n" % (UID, GID)
GROUP = "root:x:0:\ntester:x:%d:\n" % GID
KNOWN_UUIDS = ("bc31db78-3db7-4263-a087-d4cf7aaa90d4", "de3dfc63-1570-435e-80de-6d06805c4fdd", "CF67-D79F")  # fresh-fstab


class Fresh(helpers.SubvolumeRunner):
    """The fresh system as recorded, on the btrfs model of `helpers.SubvolumeRunner`: `receive` and `snapshot` copy the
    tree. The pool is mounted once `mount` ran; `rpm-ostree kargs --append` and `rebase` stage a deployment that
    `kargs` and `status` then show."""

    def __init__(self, world, pool_mounted=False, dry_run=False, exchange=True, fail=None):
        super().__init__(world, [(["findmnt", "-n", "-o", "SOURCE,UUID", "--nofsroot", "/sysroot"], 0,
                                  helpers.fixture("fresh-findmnt-sysroot.txt"), "")],
                         dry_run=dry_run, exchange=exchange, fail=fail)
        self.pool_mounted = pool_mounted
        self.disk_source = None  # the mapper of the backup disk when the test has it on LUKS (E.21, the continuation)
        self.rebooted = False
        self.kargs = helpers.fixture("fresh-kargs.txt").strip()
        self.staged = None  # the reference of a staged deployment
        self.fresh_diff = helpers.fixture("fresh-config-diff.txt")
        self.restorecon = []
        self.flatpaks = ["org.mozilla.firefox"]  # system Flatpaks of the fresh system
        self.flatpak_fails = set()
        self.owners = {}  # path: (uid, gid) where it is not the test's own: what `find` reports and `chown -h` sets
        self.unlabeled = ""  # what `restorecon -n -v` would still relabel
        for n, i in (("root", 256), ("home", 257), ("var", 258)):
            self.add(POOL + "/" + n, i)
        world.put(POOL + "/home/tester/old-file", "the fresh system's\n")

    def _spawn(self, argv, *, input, text, timeout):
        w = self.world
        if self.fail and argv[:len(self.fail)] == self.fail:
            return 1, "", "injected failure"
        if argv[:5] == ["findmnt", "-n", "-o", "SOURCE", "--target"]:  # the disk is a directory of the test
            return (0, self.disk_source + "\n", "") if self.disk_source else (1, "", "")
        if argv[:3] == ["lsblk", "-J", "-b"] and self.disk_source and argv[-1] == self.disk_source:
            return 0, helpers.lsblk_out(helpers.node(self.disk_source, type_="crypt", fstype="btrfs", children=[
                helpers.node("/dev/vdz2", fstype="crypto_LUKS", label="smartsnap-backup", uuid=DISK_LUKS)])), ""
        if argv == ["systemctl", "reboot"]:
            self.rebooted = True
            return 0, "", ""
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
        if argv[:3] == ["btrfs", "subvolume", "list"]:
            top = sorted((sv["id"], p[len(POOL) + 1:]) for p, sv in self.subvols.items()
                         if os.path.dirname(p) == POOL)
            return 0, "".join("ID %d gen 1 top level 5 path %s\n" % t for t in top), ""
        if argv[:3] == ["btrfs", "send", argv[2] if len(argv) > 2 else ""] and "|" in argv:
            src, dest = argv[2], argv[-1]
            target = dest + "/" + os.path.basename(src)
            shutil.copytree(w.path(src), w.path(target), symlinks=True)
            self._new(target, received="recv-of-" + os.path.basename(src), ro=True)
            return 0, "", "At subvol " + os.path.basename(src)
        if argv[:3] == ["btrfs", "subvolume", "snapshot"]:
            shutil.copytree(w.path(argv[3]), w.path(argv[4]), symlinks=True)
            self._new(argv[4], parent=self.subvols[argv[3]]["uuid"])
            return 0, "", ""
        if argv[:3] == ["btrfs", "subvolume", "create"]:
            os.mkdir(w.path(argv[3]))
            self._new(argv[3])
            return 0, "", ""
        if argv[:2] == ["mkdir", "-p"]:
            os.makedirs(w.path(argv[2]), exist_ok=True)
            return 0, "", ""
        if argv[0] == "rmdir":
            os.rmdir(w.path(argv[1]))
            return 0, "", ""
        if argv[0] in ("chattr", "chown", "chmod") and argv[1] != "-h":
            return 0, "", ""
        if argv[0] == "selinuxenabled":
            return 0, "", ""
        if argv[:2] == ["matchpathcon", "-n"]:  # the labels the fresh system's policy gives (recorded 2026-11-21)
            return 0, {"/var/home/tester/.cache": "system_u:object_r:cache_home_t:s0\n",
                       "/var/home/tester/VMs": "system_u:object_r:user_home_t:s0\n"}[argv[2]], ""
        if argv[0] == "chcon":
            return 0, "", ""
        if argv[:3] == ["ostree", "admin", "config-diff"]:
            return 0, self.fresh_diff, ""
        if argv[0] == "tar":
            for x in argv[1:]:
                assert not x.startswith("/") or x.startswith(w.root), "outside the test tree: %r" % argv
            proc = subprocess.run(argv, input=input, capture_output=True)
            return proc.returncode, proc.stdout if not text else proc.stdout.decode(), proc.stderr.decode()
        if argv[:4] == ["cp", "-a", "--no-target-directory", argv[3] if len(argv) > 3 else ""]:
            shutil.copy2(w.path(argv[3]), w.path(argv[4]), follow_symlinks=False)
            return 0, "", ""
        if argv[0] == "restorecon":
            self.restorecon.append(argv)
            return 0, self.unlabeled if "-n" in argv else "", ""
        if argv[:3] == ["btrfs", "inspect-internal", "rootid"]:  # the subvolume mounted there: at boot, the pool's name
            return 0, "%d\n" % self.subvols[POOL + {"/var/home": "/home", "/var": "/var"}[argv[3]]]["id"], ""
        if argv == ["findmnt", "-n", "-o", "SOURCE", "-M", DISK]:  # the disk as the person opened it (7.1)
            return 0, "/dev/mapper/smartsnap-backup\n", ""
        if argv[:2] == ["lsblk", "-J"] and argv[-1] == "/dev/mapper/smartsnap-backup":
            return 0, helpers.lsblk_out(helpers.node("/dev/mapper/smartsnap-backup", "crypt", fstype="btrfs", children=[
                helpers.node("/dev/sda2", "part", fstype="crypto_LUKS")])), ""
        if argv[:2] == ["flatpak", "remotes"]:
            return 0, "flathub\nfedora\n", ""
        if argv[:2] == ["flatpak", "list"]:
            return 0, "".join(a + "\n" for a in self.flatpaks), ""
        if argv[:2] == ["flatpak", "install"]:
            app = argv[-1].split("//")[0]
            if app in self.flatpak_fails:
                return 1, "", "error: Unable to connect"
            self.flatpaks.append(app)
            return 0, "", ""
        if argv[0] in ("podman", "systemctl") or argv == ["rpm-ostree", "status"]:  # the report of C5
            return 0, "%s output\n" % argv[0], ""
        if argv == ["bluetoothctl", "list"]:  # no /var/lib/bluetooth/<address> and no adapter
            return 1, "", "No default controller available"
        if argv[:2] == ["du", "-sb"]:
            inodes = {}
            for root, _, names in os.walk(w.path(argv[2])):
                for n in names:
                    st = os.lstat(os.path.join(root, n))
                    inodes[st.st_ino] = st.st_size
            return 0, "%d\t%s\n" % (sum(inodes.values()), argv[2]), ""
        if argv[0] == "find" and argv[2:] == ["-printf", "%U %G %P\\0"]:
            top = argv[1]
            out = []
            for rel in sorted(fstree.walk_tree(w.path(top))):
                st = os.lstat(os.path.join(w.path(top), rel) if rel else w.path(top))
                uid, gid = self.owners.get(os.path.join(top, rel) if rel else top, (st.st_uid, st.st_gid))
                out.append("%d %d %s\0" % (uid, gid, rel))
            return 0, "".join(out), ""
        if argv[:4] == ["cp", "-a", "--reflink=auto", "--no-target-directory"]:
            src, dst = argv[4], argv[5]
            shutil.copytree(w.path(src), w.path(dst), symlinks=True)
            for p, o in list(self.owners.items()):
                if p == src or p.startswith(src + "/"):
                    self.owners[dst + p[len(src):]] = o
            return 0, "", ""
        if argv[:3] == ["rm", "-rf", "--one-file-system"]:
            shutil.rmtree(w.path(argv[3]))
            return 0, "", ""
        if argv[:2] == ["chown", "-h"]:
            uid, gid = map(int, argv[2].split(":"))
            for p in argv[4:]:
                self.owners[p] = (uid, gid)
            return 0, "", ""
        if argv[:2] == ["blkid", "-U"]:
            return (0, "/dev/x\n", "") if argv[2] in KNOWN_UUIDS else (2, "", "")
        return super()._spawn(argv, input=input, text=text, timeout=timeout)


class RestoreWorld(helpers.World):
    def setUp(self):
        super().setUp()
        self.put("/run/ostree-booted")
        self.put("/etc/fstab", helpers.fixture("fresh-fstab"))
        self.put("/etc/passwd", PASSWD)
        self.put("/etc/group", GROUP)
        self.put("/proc/sys/kernel/random/boot_id", "boot-1\n")
        self.put("/proc/cmdline", "BOOT_IMAGE=x " + helpers.fixture("fresh-kargs.txt"))
        self.put(DISK + "/smartsnap/config.toml", 'pool = "/var/mnt/btr_pool"\nuser = "tester"\n')
        self.mkdir(DISK + "/bazzite_var/var." + STAMP)
        self.backup()

    def backup(self, home=HOME, reference=NVIDIA, version="44.20261012.1", kargs=None, subvolumes=None,
               etc_diff="", etc_files=None, machine=None, passwd="", group=""):
        """A `home` snapshot on the disk: the user's files and a bundle (E.2) with the excluded `.cache` (CoW) and
        `VMs` (no-CoW) of `tester`, which the snapshot does not contain (B4), and one of `var`."""
        self.put(home + "/tester/Documents/note.txt", "from the backup\n")
        files = {n: "x\n" for n in helpers.BUNDLE_REQUIRED}
        files["image.json"] = json.dumps({"reference": reference, "version": version, "layered_requested": []})
        files["kargs.txt"] = kargs if kargs is not None else helpers.fixture("rpm-ostree-kargs.txt")
        files["machine.json"] = json.dumps(dict(machine or {}, user={"name": "tester", "uid": 1000, "gid": 1000,
                                                                      "home": "/home/tester"}))
        files.update({"etc-passwd": PASSWD, "etc-group": GROUP, "usr-lib-passwd": passwd, "usr-lib-group": group})
        files["subvolumes.json"] = json.dumps(subvolumes if subvolumes is not None else [
            {"subvolume": "home", "path": "tester/.cache", "id": 271, "nocow": False, "uid": UID, "gid": GID, "mode": 0o700},
            {"subvolume": "home", "path": "tester/VMs", "id": 272, "nocow": True, "uid": UID, "gid": GID, "mode": 0o755},
            {"subvolume": "var", "path": "lib/machines", "id": 273, "nocow": False, "uid": 0, "gid": 0, "mode": 0o700}])
        files["etc-diff.txt"] = etc_diff
        files["etc.tar"] = helpers.etc_tar(etc_files or {})
        helpers.write_bundle(self, home, files)

    def restore(self, runner, answers=None, date=None, etc_take=None, etc_keep=None, var_take=None, var_keep=None,
                flatpak_skip=None):
        """`answers` are the lines typed, in order (True and False stand for "y" and "n"), then the end of input;
        None answers every question with "y". `asked` holds the questions without their `[y/N]` hints."""
        answers = None if answers is None else list(answers)
        asked = []

        def ask(question):
            asked.append(question.split(" [")[0])
            if answers is None:
                return "y"
            if not answers:
                return None
            typed = answers.pop(0)
            return {True: "y", False: "n"}.get(typed, typed)
        ctx = self.make_ctx(runner)
        out = helpers.call(restore_system.cmd_restore_system, ctx, argparse.Namespace(backup_root=DISK, date=date, etc_take=etc_take,
                                                                                    etc_keep=etc_keep, var_take=var_take,
                                                                                    var_keep=var_keep,
                                                                                    flatpak_skip=flatpak_skip),
                           line=ask)
        return out, asked

    def state(self):
        return json.loads(self.read(POOL + "/.smartsnap-restore/state.json"))


class DiskAndPoolTests(RestoreWorld):
    def test_without_the_configuration_on_the_disk_nothing_happens(self):
        runner = Fresh(self)
        os.remove(self.path(DISK + "/smartsnap/config.toml"))
        out, _ = self.restore(runner)
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("not a backup disk written by `smartsnap send`", str(out.code))
        self.assertEqual(runner.mutating_calls(), [])

    def test_the_pool_is_mounted_and_its_fstab_line_added_keeping_the_old_file(self):
        runner = Fresh(self)
        out, asked = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertIn(["mkdir", "-p", POOL], runner.mutating_calls())
        self.assertIn(["mount", "-o", "subvolid=5", DEVICE, POOL], runner.mutating_calls())
        self.assertEqual(self.read("/etc/fstab"), helpers.fixture("fresh-fstab") + POOL_LINE + "\n")
        self.assertEqual(self.read("/etc/fstab.before-restore.20261115T100000"), helpers.fixture("fresh-fstab"))
        self.assertIn(POOL_LINE, out.out)

    def test_declining_the_pool_changes_nothing(self):
        runner = Fresh(self)
        out, _ = self.restore(runner, answers=(False,))
        self.assertIsInstance(out.code, errors.Declined)
        self.assertEqual(runner.mutating_calls(), [])
        self.assertEqual(self.read("/etc/fstab"), helpers.fixture("fresh-fstab"))

    def test_a_pool_line_for_another_file_system_stops_the_run(self):
        self.put("/etc/fstab", helpers.fixture("fresh-fstab") + "UUID=other /var/mnt/btr_pool btrfs subvolid=5 0 0\n")
        runner = Fresh(self)
        out, _ = self.restore(runner)
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("UUID=other", str(out.code))
        self.assertEqual(runner.mutating_calls(), [])

    def test_a_dry_run_shows_the_pool_and_changes_nothing(self):
        runner = Fresh(self, dry_run=True)
        out, asked = self.restore(runner)
        self.assertEqual(out.code, 0)
        self.assertIn(POOL_LINE, out.out)
        self.assertEqual((asked, runner.mutating_calls()), ([], []))
        self.assertEqual(self.read("/etc/fstab"), helpers.fixture("fresh-fstab"))

    def test_a_damaged_bundle_stops_before_anything_else(self):
        self.put("/etc/fstab", helpers.fixture("fresh-fstab") + POOL_LINE + "\n")
        self.put(HOME + "/.smartsnap/capture/kargs.txt", "changed\n")
        runner = Fresh(self, pool_mounted=True)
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
        runner = Fresh(self, pool_mounted=True)
        out, asked = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertEqual(asked, ["Do this?", "Reboot now?"])  # phase B's and B9's, none for phase A
        self.assertEqual([c for c in runner.mutating_calls() if c[0] == "rpm-ostree"], [])
        self.assertEqual(self.state()["steps"]["A6"]["skipped"], "nothing staged")

    def test_a_missing_argument_is_added_then_a_reboot_is_asked_for_and_checked(self):
        self.backup(kargs=helpers.fixture("rpm-ostree-kargs.txt").strip() + " mitigations=off\n")
        runner = Fresh(self, pool_mounted=True)
        out, _ = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertEqual(runner.mutating_calls(), [["rpm-ostree", "kargs", "--append=mitigations=off"], ["systemctl", "reboot"]])
        self.assertIn("Rebooting.", out.out)  # answered yes
        self.assertEqual(self.state()["steps"]["A5"]["kargs"], ["mitigations=off"])
        self.assertEqual(self.state()["reboot"], {"after": "A", "boot_id": "boot-1"})

        again = Fresh(self, pool_mounted=True)
        again.kargs, again.staged = runner.kargs, runner.staged
        out, asked = self.restore(again)
        self.assertIn("still the same boot", out.out)
        # the same boot (the reboot did not happen): the question again and nothing else (E.21)
        self.assertEqual((asked, again.mutating_calls()), (["Reboot now?"], [["systemctl", "reboot"]]))

        self.put("/proc/sys/kernel/random/boot_id", "boot-2\n")
        self.put("/proc/cmdline", "BOOT_IMAGE=x " + runner.kargs + "\n")
        after = Fresh(self, pool_mounted=True)
        after.kargs = runner.kargs
        out, _ = self.restore(after)
        self.assertEqual(out.code, 0, out)
        self.assertEqual([c for c in after.mutating_calls() if c[0] == "rpm-ostree"], [])
        self.assertIn("verified", self.state()["steps"]["A6"])
        self.assertIn("Phase B, the data", out.out)

    def test_after_the_reboot_a_missing_argument_is_a_verification_error(self):
        self.backup(kargs=helpers.fixture("rpm-ostree-kargs.txt").strip() + " mitigations=off\n")
        self.restore(Fresh(self, pool_mounted=True))
        self.put("/proc/sys/kernel/random/boot_id", "boot-2\n")  # /proc/cmdline still without it
        after = Fresh(self, pool_mounted=True)
        after.kargs += " mitigations=off"
        out, _ = self.restore(after)
        self.assertIsInstance(out.code, errors.VerificationError)
        self.assertIn("mitigations=off", str(out.code))

    def test_a_dry_run_with_nothing_for_phase_a_plans_phase_b(self):
        # the drill on the host (M6): same image and arguments, so phase A has nothing to do and needs no reboot
        runner = Fresh(self, pool_mounted=True, dry_run=True)
        out, asked = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertEqual(asked, [])
        self.assertIn("phase A has nothing to do; phase B follows without a reboot", out.out)
        self.assertIn("B5  exchange", out.out)
        self.assertIn("phase C is planned after the reboot of phase B", out.out)
        self.assertEqual(runner.mutating_calls(), [])
        self.assertFalse(self.exists(POOL + "/.smartsnap-restore"))

    def test_a_dry_run_stops_after_phase_a_when_it_has_work(self):
        self.backup(kargs=helpers.fixture("rpm-ostree-kargs.txt").strip() + " mitigations=off\n")
        runner = Fresh(self, pool_mounted=True, dry_run=True)
        out, _ = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertIn("A5  add kernel arguments: mitigations=off", out.out)
        self.assertIn("phases B and C are planned after phase A and its reboot", out.out)
        self.assertNotIn("Phase B", out.out)
        self.assertEqual(runner.mutating_calls(), [])

    def test_a_dry_run_stops_after_phase_a_when_another_version_ran_the_backup(self):
        self.backup(version="44.20261001")
        out, asked = self.restore(Fresh(self, pool_mounted=True, dry_run=True))
        self.assertEqual((out.code, asked), (0, []))
        self.assertIn("phases B and C are planned after phase A and its reboot", out.out)
        self.assertNotIn("Phase B", out.out)

    def test_a_dry_run_stops_after_phase_a_when_a_deployment_is_staged(self):
        runner = Fresh(self, pool_mounted=True, dry_run=True)
        runner.staged = NVIDIA  # an update waits for the next boot: /etc after it is not the /etc of now
        out, _ = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertIn("a deployment is staged for the next boot", out.out)
        self.assertNotIn("Phase B", out.out)

    def test_another_image_is_refused(self):
        self.backup(reference="ostree-image-signed:docker://ghcr.io/ublue-os/bazzite:stable")
        runner = Fresh(self, pool_mounted=True)
        out, _ = self.restore(runner)
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("ghcr.io/ublue-os/bazzite,", str(out.code))
        self.assertEqual(runner.mutating_calls(), [])

    def test_another_version_is_a_separate_question_and_rebases_to_its_build_tag(self):
        self.backup(version="44.20261001")
        runner = Fresh(self, pool_mounted=True)
        out, asked = self.restore(runner, answers=(True, True))
        self.assertEqual(out.code, 0, out)
        self.assertIn("Go back to the version of the backup", asked[0])
        self.assertEqual(runner.mutating_calls(), [["rpm-ostree", "rebase", NVIDIA + "-44.20261001"]])
        self.assertIn("Reboot now", out.out)

    def test_declining_the_older_version_keeps_the_installed_one(self):
        self.backup(version="44.20261001")
        runner = Fresh(self, pool_mounted=True)
        out, asked = self.restore(runner, answers=(False, True))
        self.assertEqual(out.code, 0, out)
        self.assertEqual(asked[1], "Do this?")  # phase B
        self.assertEqual([c for c in runner.mutating_calls() if c[0] == "rpm-ostree"], [])
        self.assertEqual(self.state()["steps"]["A3"]["skipped"], "nothing to do")


class ChoiceTests(RestoreWorld):
    def setUp(self):
        super().setUp()
        self.put("/etc/fstab", helpers.fixture("fresh-fstab") + POOL_LINE + "\n")

    def test_a_home_without_its_var_partner_is_not_chosen(self):
        self.backup(home=DISK + "/bazzite_home/home.20261121T0900")  # newer, but no var.20261121T0900
        out, _ = self.restore(Fresh(self, pool_mounted=True))
        self.assertEqual(self.state()["backup"]["home"], "home." + STAMP)
        self.assertIn("home.%s" % STAMP, out.out)

    def test_a_savepoint_pair_is_chosen_by_date(self):
        self.backup(home=DISK + "/bazzite_home/home-savepoint.20261118T0800")
        self.mkdir(DISK + "/bazzite_var/var-savepoint.20261118T0800")
        self.restore(Fresh(self, pool_mounted=True), date="2026-11-18")
        self.assertEqual(self.state()["backup"]["home"], "home-savepoint.20261118T0800")
        self.assertEqual(self.state()["backup"]["var"], "var-savepoint.20261118T0800")
        self.assertEqual(self.state()["backup"]["kind"], "savepoint")

    def test_a_rerun_continues_the_recorded_backup_and_refuses_another_date(self):
        self.backup(home=DISK + "/bazzite_home/home-savepoint.20261118T0800")
        self.mkdir(DISK + "/bazzite_var/var-savepoint.20261118T0800")
        self.restore(Fresh(self, pool_mounted=True), date="2026-11-18")
        out, _ = self.restore(Fresh(self, pool_mounted=True))  # no --date: the recorded one, not the newest
        self.assertEqual(out.code, 0, out)
        self.assertIn("home-savepoint.20261118T0800", out.out)
        out, _ = self.restore(Fresh(self, pool_mounted=True), date="2026-11-20")
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("a restore of 2026-11-18 08:00 is in progress", str(out.code))


class PhaseBTests(RestoreWorld):
    RECEIVED = POOL + "/_btrbk_snap/home." + STAMP
    ASIDE = POOL + "/home.before-restore.20261115T100000"

    def setUp(self):
        super().setUp()
        self.put("/etc/fstab", helpers.fixture("fresh-fstab") + POOL_LINE + "\n")

    def test_home_is_received_copied_completed_and_exchanged_keeping_the_old_one(self):
        runner = Fresh(self, pool_mounted=True)
        out, _ = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        calls = runner.mutating_calls()
        self.assertIn(["btrfs", "send", HOME, "|", "btrfs", "receive", POOL + "/_btrbk_snap"], calls)
        self.assertIn(["btrfs", "subvolume", "snapshot", self.RECEIVED, POOL + "/home.restored"], calls)
        self.assertIn(["mv", "-T", "--exchange", POOL + "/home.restored", POOL + "/home"], calls)
        self.assertIn(["mv", "-T", POOL + "/home.restored", self.ASIDE], calls)
        # the backup is now `home`, the fresh system's home is kept beside it (D7)
        self.assertEqual(self.read(POOL + "/home/tester/Documents/note.txt"), "from the backup\n")
        self.assertEqual(self.read(self.ASIDE + "/tester/old-file"), "the fresh system's\n")
        self.assertFalse(self.exists(POOL + "/home.restored"))
        self.assertEqual(runner.subvols[POOL + "/home"]["parent"], runner.subvols[self.RECEIVED]["uuid"])
        self.assertTrue(runner.subvols[self.RECEIVED]["ro"])  # stays for the next incremental send (3.4)
        # B4: both excluded subvolumes of home, empty but for the note; the one of var is not touched here
        for sub in ("tester/.cache", "tester/VMs"):
            self.assertIn(POOL + "/home/" + sub, runner.subvols)
            self.assertEqual(os.listdir(self.path(POOL + "/home/" + sub)), ["NOT-BACKED-UP.txt"])
        note = self.read(POOL + "/home/tester/.cache/NOT-BACKED-UP.txt")
        self.assertIn("excluded from the backups", note)
        self.assertIn("recreated it empty on 2026-11-15", note)
        self.assertIn(["chattr", "+C", POOL + "/home.restored/tester/VMs"], calls)
        self.assertNotIn(["chattr", "+C", POOL + "/home.restored/tester/.cache"], calls)
        self.assertIn(["chmod", "700", POOL + "/home.restored/tester/.cache"], calls)
        # labelled for where they will be, not by the pool path (a new subvolume is unlabeled_t)
        self.assertIn(["chcon", "-R", "system_u:object_r:cache_home_t:s0", POOL + "/home.restored/tester/.cache"], calls)
        self.assertIn(["chcon", "-R", "system_u:object_r:user_home_t:s0", POOL + "/home.restored/tester/VMs"], calls)
        self.assertFalse(any("lib/machines" in " ".join(c) for c in calls))
        steps = self.state()["steps"]
        self.assertEqual(sorted(k for k in steps if k.startswith("B")), ["B1", "B2", "B4", "B5", "B6", "B7", "B8"])
        self.assertEqual(self.state()["exchange_home"]["aside"], self.ASIDE)

    def test_a_user_with_another_uid_stops_before_anything_is_received(self):
        self.put("/etc/passwd", "tester:x:%d:%d::/home/tester:/bin/bash\n" % (UID + 1, GID))
        runner = Fresh(self, pool_mounted=True)
        out, _ = self.restore(runner)
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("usermod -u", str(out.code))
        self.assertEqual([c for c in runner.mutating_calls() if c[0] in ("btrfs", "mv")], [])

    def test_a_missing_user_stops_the_run(self):
        self.put("/etc/passwd", "root:x:0:0:root:/root:/bin/bash\n")
        out, _ = self.restore(Fresh(self, pool_mounted=True))
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("create the user with that name first", str(out.code))

    def test_a_crash_after_the_exchange_is_resumed_without_exchanging_back(self):
        crash = Fresh(self, pool_mounted=True, fail=["mv", "-T", POOL + "/home.restored", self.ASIDE])
        out, _ = self.restore(crash)
        self.assertIsInstance(out.code, errors.Failure)
        self.assertNotIn("B5", self.state()["steps"])
        resumed = Fresh(self, pool_mounted=True)
        resumed.subvols = crash.subvols  # the same disk
        out, _ = self.restore(resumed)
        self.assertEqual(out.code, 0, out)
        self.assertNotIn(["mv", "-T", "--exchange", POOL + "/home.restored", POOL + "/home"], resumed.mutating_calls())
        self.assertEqual(self.read(POOL + "/home/tester/Documents/note.txt"), "from the backup\n")
        self.assertEqual(self.read(self.ASIDE + "/tester/old-file"), "the fresh system's\n")

    def test_without_exchange_two_renames_give_the_same_result(self):
        runner = Fresh(self, pool_mounted=True, exchange=False)
        out, _ = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertIn(["mv", "-T", POOL + "/home", self.ASIDE], runner.mutating_calls())
        self.assertEqual(self.read(POOL + "/home/tester/Documents/note.txt"), "from the backup\n")
        self.assertEqual(self.read(self.ASIDE + "/tester/old-file"), "the fresh system's\n")

    def test_an_interrupted_receive_is_moved_aside_not_deleted(self):
        runner = Fresh(self, pool_mounted=True)
        self.put(self.RECEIVED + "/half", "partial\n")
        runner.subvols[self.RECEIVED] = {"id": 290, "uuid": "u", "parent": "-", "received": "-", "ro": False}
        out, _ = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertEqual(self.read(self.RECEIVED + ".interrupted.20261115T100000/half"), "partial\n")
        self.assertEqual(self.state()["steps"]["B1"]["interrupted_moved_to"], self.RECEIVED + ".interrupted.20261115T100000")

    def test_a_received_snapshot_from_an_earlier_run_is_not_received_again(self):
        first = Fresh(self, pool_mounted=True, fail=["btrfs", "subvolume", "snapshot"])
        self.restore(first)
        again = Fresh(self, pool_mounted=True)
        again.subvols = first.subvols
        out, _ = self.restore(again)
        self.assertEqual(out.code, 0, out)
        self.assertFalse(any("receive" in c for c in again.mutating_calls()))

    def test_an_fstab_line_that_would_fail_at_boot_is_reported(self):
        self.put("/etc/fstab", helpers.fixture("fresh-fstab") + POOL_LINE + "\n"
                 "UUID=bc31db78-3db7-4263-a087-d4cf7aaa90d4 /data btrfs subvol=data 0 0\n")
        out, _ = self.restore(Fresh(self, pool_mounted=True))
        self.assertIsInstance(out.code, errors.VerificationError)
        self.assertIn("/data: subvolume data does not exist", str(out.code))

    def test_an_excluded_path_with_content_in_the_backup_stops_the_step(self):
        self.put(HOME + "/tester/.cache/unexpected", "x")
        out, _ = self.restore(Fresh(self, pool_mounted=True))
        self.assertIsInstance(out.code, errors.VerificationError)
        self.assertIn("recorded as an excluded subvolume", str(out.code))
        self.assertNotIn("B5", self.state()["steps"])


class EtcTests(RestoreWorld):
    """B6 through the command (7.6, E.21): the fresh reference, the plan, the switches, the files, the resume."""
    FRESH_DIFF = "M    locale.conf\nM    chrony.conf\n"
    OLD = {"sudoers.d": None, "sudoers.d/90-tester": "tester ALL=(ALL) ALL\n", "locale.conf": "LANG=de_DE.UTF-8\n",
           "chrony.conf": "server old.example\n", "foo": None, "foo/a.conf": "a=1\n", "fstab": "old fstab\n"}
    OLD_DIFF = "".join("%s    %s\n" % ("M" if p in ("locale.conf", "chrony.conf", "fstab") else "A", p) for p in sorted(OLD))
    STAMP_ETC = "20261115T100000"

    def setUp(self):
        super().setUp()
        self.put("/etc/fstab", helpers.fixture("fresh-fstab") + POOL_LINE + "\n")
        self.put("/etc/locale.conf", "LANG=en_US.UTF-8\n")
        self.put("/etc/chrony.conf", "server fresh.example\n")
        self.mkdir("/etc/sudoers.d")
        self.backup(etc_diff=self.OLD_DIFF, etc_files=self.OLD)

    def runner(self, **kw):
        r = Fresh(self, pool_mounted=True, **kw)
        r.fresh_diff = self.FRESH_DIFF
        return r

    def test_taken_kept_and_never_as_the_plan_says(self):
        runner = self.runner()
        out, _ = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertIn("1 kept as on this system", out.out)
        self.assertIn("take  sudoers.d/90-tester: only the old system changed it", out.out)
        self.assertIn("take  locale.conf: a setting the person chose at installation", out.out)
        self.assertIn("keep  chrony.conf: changed on both systems", out.out)
        self.assertIn("  1 keep  chrony.conf: changed on both systems; the fresh one is kept\n            2 differing lines", out.out)
        self.assertEqual(self.read("/etc/sudoers.d/90-tester"), "tester ALL=(ALL) ALL\n")
        self.assertEqual(self.read("/etc/foo/a.conf"), "a=1\n")  # its directory created from etc.tar
        self.assertEqual(self.read("/etc/locale.conf"), "LANG=de_DE.UTF-8\n")
        self.assertEqual(self.read("/etc/locale.conf.before-restore." + self.STAMP_ETC), "LANG=en_US.UTF-8\n")  # D7
        self.assertEqual(self.read("/etc/chrony.conf"), "server fresh.example\n")
        self.assertTrue(self.read("/etc/fstab").startswith(helpers.fixture("fresh-fstab")))  # never transferred
        self.assertIn(["restorecon", "-R", "/etc"], runner.restorecon)
        sums = json.loads(self.read(POOL + "/.smartsnap-restore/fresh-etc/sums.json"))
        self.assertEqual(sorted(sums), ["chrony.conf", "fstab", "locale.conf", "sudoers.d"])  # what existed here
        self.assertEqual(self.read(POOL + "/.smartsnap-restore/fresh-etc/config-diff.txt"), self.FRESH_DIFF)
        self.assertEqual(sorted(self.state()["steps"]["B6"]["taken"]), ["foo/a.conf", "locale.conf", "sudoers.d/90-tester"])

    def test_a_declined_plan_then_a_switch_takes_the_file(self):
        out, _ = self.restore(self.runner(), answers=(True, False))  # phase B for home yes, /etc no
        self.assertIsInstance(out.code, errors.Declined)
        self.assertEqual(self.read("/etc/chrony.conf"), "server fresh.example\n")
        out, _ = self.restore(self.runner(), etc_take=["/etc/chrony.conf"])
        self.assertEqual(out.code, 0, out)
        self.assertIn("take  chrony.conf: changed on both systems; the fresh one is kept (switched)", out.out)
        self.assertEqual(self.read("/etc/chrony.conf"), "server old.example\n")
        self.assertEqual(self.state()["etc_switches"], {"chrony.conf": "take"})

    def test_the_template_is_accepted_with_enter(self):
        """Section 8: Enter takes the defaults; nothing else is asked."""
        out, asked = self.restore(self.runner(), answers=(True, ""))
        self.assertEqual(out.code, 0, out)
        self.assertEqual(asked, ["Do this?", "Take these?", "Reboot now?"])
        self.assertEqual(self.read("/etc/chrony.conf"), "server fresh.example\n")
        self.assertEqual(self.state()["etc_switches"], {})

    def test_numbers_switch_items_then_apply(self):
        out, asked = self.restore(self.runner(), answers=(True, "n", "1 4", "", "y"))
        self.assertEqual(out.code, 0, out)
        self.assertEqual(asked, ["Do this?", "Take these?", "Numbers to switch (1-4), an empty line ends:",
                                 "Numbers to switch (1-4), an empty line ends:", "Apply?", "Reboot now?"])
        self.assertIn("1 take  chrony.conf: changed on both systems; the fresh one is kept (switched)", out.out)
        self.assertEqual(self.read("/etc/chrony.conf"), "server old.example\n")
        self.assertFalse(self.exists("/etc/sudoers.d/90-tester"))
        self.assertEqual(self.state()["etc_switches"], {"chrony.conf": "take", "sudoers.d/90-tester": "keep"})

    def test_no_at_apply_goes_back_to_the_table(self):
        out, _ = self.restore(self.runner(), answers=(True, "n", "1", "", "n", "1", "", "y"))
        self.assertEqual(out.code, 0, out)
        self.assertEqual(self.read("/etc/chrony.conf"), "server fresh.example\n")
        self.assertEqual(self.state()["etc_switches"], {})

    def test_an_answer_not_offered_is_asked_again(self):
        out, asked = self.restore(self.runner(), answers=(True, "maybe", "n", "9", "x", "", "y"))
        self.assertEqual(out.code, 0, out)
        self.assertEqual(asked.count("Take these?"), 2)
        self.assertIn("Please answer n or y.", out.err)
        self.assertEqual(out.err.count("Please give numbers from 1 to 4."), 2)

    def test_q_and_the_end_of_input_stop_without_a_change(self):
        """`q`, Ctrl-C and no terminal (the end of input here) stop at the template: nothing written, nothing kept."""
        for answers in ((True, "n", "1", "", "q"), ("n", "1"), ()):  # phase B for home is asked in the first run only
            out, _ = self.restore(self.runner(), answers=answers)
            self.assertIsInstance(out.code, errors.Declined, answers)
            self.assertIn("--etc-take PATH and --etc-keep PATH", str(out.code))
            self.assertFalse(self.exists("/etc/sudoers.d/90-tester"))
            self.assertNotIn("etc_switches", self.state())

    def test_a_switch_kept_from_an_earlier_run(self):
        """Section 8: the answers are kept once confirmed; a later run applies them and asks only `Apply?`."""
        out, _ = self.restore(self.runner(fail=["restorecon", "-R", "/etc"]), etc_keep=["locale.conf"])
        self.assertIsInstance(out.code, errors.Failure)
        out, asked = self.restore(self.runner())
        self.assertEqual(asked, ["Apply?", "Reboot now?"])
        self.assertIn("(the answers of an earlier run)", out.out)
        self.assertEqual(out.code, 0, out)
        self.assertEqual(self.read("/etc/locale.conf"), "LANG=en_US.UTF-8\n")

    def test_a_switch_for_a_file_outside_the_plan_stops(self):
        out, _ = self.restore(self.runner(), etc_take=["fstab"])
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("not in it: fstab", str(out.code))

    def test_a_rerun_after_a_crash_uses_the_reference_taken_first(self):
        crash = self.runner(fail=["restorecon", "-R", "/etc"])
        out, _ = self.restore(crash)
        self.assertIsInstance(out.code, errors.Failure)
        self.assertEqual(self.read("/etc/locale.conf"), "LANG=de_DE.UTF-8\n")  # written before the crash
        resumed = self.runner()
        resumed.subvols = crash.subvols
        out, _ = self.restore(resumed)
        self.assertEqual(out.code, 0, out)
        self.assertNotIn(["ostree", "admin", "config-diff"], [c for c, _ in resumed.calls])
        self.assertEqual(self.state()["steps"]["B6"].get("found"), "already in place")
        self.assertEqual(self.read("/etc/locale.conf.before-restore." + self.STAMP_ETC), "LANG=en_US.UTF-8\n")

    def test_a_directory_that_exists_keeps_its_own_mode(self):
        os.chmod(self.path("/etc/sudoers.d"), 0o750)  # etc.tar records it with 0755
        out, _ = self.restore(self.runner())
        self.assertEqual(out.code, 0, out)
        self.assertEqual(os.stat(self.path("/etc/sudoers.d")).st_mode & 0o7777, 0o750)
        self.assertEqual(self.state()["steps"]["B6"]["directories"], ["foo"])

    def test_labels_that_restorecon_would_still_change_fail_the_step(self):
        runner = self.runner()
        runner.unlabeled = "Would relabel /etc/sudoers.d/90-tester from unlabeled_t to etc_t\n"
        out, _ = self.restore(runner)
        self.assertIsInstance(out.code, errors.VerificationError)
        self.assertIn("step B6 did not have its effect", str(out.code))
        self.assertNotIn("B6", self.state()["steps"])

    def test_a_dry_run_shows_the_plan_and_writes_nothing(self):
        self.restore(self.runner(), answers=(False,))  # phase A done, phase B for home declined
        runner = self.runner(dry_run=True)
        out, _ = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertIn("take  sudoers.d/90-tester", out.out)
        self.assertFalse(self.exists("/etc/sudoers.d/90-tester"))
        self.assertFalse(self.exists(POOL + "/.smartsnap-restore/fresh-etc"))


class VarTests(RestoreWorld):
    """B7 through the command (7.5, E.21): taken by default, the template, the room, the ids, the exchange."""
    VAR = DISK + "/bazzite_var/var." + STAMP
    MACHINE = {"sys_vendor": "LENOVO", "board_name": "LNVNB161216", "product_name": "82B5", "product_uuid": None,
               "bluetooth_adapters": ["B4:0E:DE:96:17:65"]}
    DEFAULT = ["lib/containers", "lib/flatpak", "usrlocal"]

    def setUp(self):
        super().setUp()
        self.put(self.VAR + "/lib/flatpak/repo/objects/ab.file", "runtime\n")
        self.put(self.VAR + "/lib/containers/storage/db.sql", "containers\n")
        self.put(self.VAR + "/usrlocal/bin/hello.sh", "echo hello\n")
        self.put(self.VAR + "/lib/bluetooth/B4:0E:DE:96:17:65/settings", "[General]\n")
        self.put(self.VAR + "/lib/systemd/random-seed", "seed")
        self.put(self.VAR + "/lib/oomd/state", "s\n")
        self.put(POOL + "/var/lib/flatpak/repo/fresh.file", "the fresh system's\n")
        self.put(POOL + "/var/log/fresh.log", "log\n")
        self.backup(machine=self.MACHINE)
        out, asked = self.restore(self.runner(), answers=("y", "y", "n", ""))  # the pool, phase B; B7: n, no number, stop
        self.assertIsInstance(out.code, errors.Declined, out)
        self.assertEqual(asked[-3:], ["Take these?", "Numbers to switch (1-3), an empty line ends:", "Apply?"])

    def runner(self, **kw):
        return Fresh(self, pool_mounted=True, **kw)

    def this_machine(self):
        for field in ("sys_vendor", "board_name", "product_name"):
            self.put("/sys/class/dmi/id/" + field, self.MACHINE[field] + "\n")
        self.mkdir("/var/lib/bluetooth/B4:0E:DE:96:17:65")

    def rerun_runner(self):
        """A runner for the run after a crash: the btrfs model starts again, so the subvolume the crashed run made
        is registered as what it is, a snapshot of `var`."""
        runner = self.runner()
        sv_id = self.state().get("exchange_var", {}).get("new", 400)  # the id the exchange recorded, if it got there
        runner.subvols[POOL + "/var.restored"] = {"id": sv_id, "uuid": "uuid-%d" % sv_id, "received": "-", "ro": False,
                                                  "parent": runner.subvols[POOL + "/var"]["uuid"]}
        return runner

    def taken(self):
        return sorted(self.state()["steps"][restore_var.COPY_STEP]["taken"])

    def test_every_offered_directory_is_taken_by_default_and_var_exchanged(self):
        out, asked = self.restore(self.runner(), answers=("",))
        self.assertEqual(out.code, 0, out)
        self.assertEqual(asked, ["Take these?", "Reboot now?"])
        self.assertRegex(out.out, r"1 take  lib/flatpak +\d+ KiB  \(step C2 then installs nothing from the list\)")
        self.assertIn("not offered: lib/bluetooth (the backup is of another machine)", out.out)
        self.assertIn("not offered: lib/fprint (not in the backup)", out.out)
        self.assertEqual(self.taken(), self.DEFAULT)
        self.assertEqual(self.read(POOL + "/var/lib/flatpak/repo/objects/ab.file"), "runtime\n")
        self.assertFalse(self.exists(POOL + "/var/lib/flatpak/repo/fresh.file"))  # the directory is replaced
        self.assertEqual(self.read(POOL + "/var/usrlocal/bin/hello.sh"), "echo hello\n")
        self.assertEqual(self.read(POOL + "/var/log/fresh.log"), "log\n")  # the rest of var is the fresh one
        self.assertFalse(self.exists(POOL + "/var/lib/systemd"))  # never taken
        old = self.state()["exchange_var"]["aside"]
        self.assertEqual(self.read(old + "/lib/flatpak/repo/fresh.file"), "the fresh system's\n")  # nothing deleted
        self.assertIn("B7", self.state()["steps"])
        self.assertIn("B8", self.state()["steps"])

    def test_on_the_same_machine_bluetooth_is_offered(self):
        self.this_machine()
        out, _ = self.restore(self.runner(), answers=("",))
        self.assertEqual(out.code, 0, out)
        self.assertEqual(self.taken(), ["lib/bluetooth", "lib/containers", "lib/flatpak", "usrlocal"])
        self.assertIn("not offered: lib/fprint (not in the backup)", out.out)

    def test_flags_leave_one_out_and_add_one(self):
        out, _ = self.restore(self.runner(), answers=("",), var_keep=["/var/lib/flatpak"], var_take=["lib/oomd/"])
        self.assertEqual(out.code, 0, out)
        self.assertRegex(out.out, r"1 keep  lib/flatpak +\d+ KiB  \(switched\)")
        self.assertRegex(out.out, r"4 take  lib/oomd +\d+ KiB  \(added with --var-take\)")
        self.assertEqual(self.taken(), ["lib/containers", "lib/oomd", "usrlocal"])
        self.assertEqual(self.read(POOL + "/var/lib/flatpak/repo/fresh.file"), "the fresh system's\n")
        self.assertEqual(self.state()["var_switches"], {"lib/flatpak": "keep", "lib/oomd": "take"})

    def test_paths_that_cannot_be_taken_are_refused(self):
        for take, keep, message in ((["lib/systemd"], None, "lib/systemd is never taken"),
                                    (["lib"], None, "lib/rpm-ostree is never taken"),
                                    (["../etc"], None, "not a directory below /var"),
                                    (["lib/nothing"], None, "not a directory in the backup's var"),
                                    (None, ["lib/fprint"], "these are not in it: lib/fprint")):
            out, _ = self.restore(self.runner(), answers=("",), var_take=take, var_keep=keep)
            self.assertIsInstance(out.code, errors.PreconditionError, take)
            self.assertIn(message, str(out.code))
        self.assertFalse(self.exists(POOL + "/var.restored"))

    def test_nothing_taken_skips_b7_and_leaves_var_as_installed(self):
        out, _ = self.restore(self.runner(), answers=("n", "1 2 3", "", "y"))
        self.assertEqual(out.code, 0, out)
        self.assertIn("Step B7: nothing is taken from var; it stays as installed.", out.out)
        self.assertEqual(self.state()["steps"]["B7"]["skipped"], "nothing taken from var")
        self.assertFalse(self.exists(POOL + "/var.restored"))
        self.assertNotIn("exchange_var", self.state())

    def test_too_little_room_stops_before_anything_is_copied(self):
        with mock.patch.object(restore_var, "fs_usage", return_value={"free_bytes": 10}):
            out, _ = self.restore(self.runner(), answers=("",))
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("and the pool has 0 KiB free", str(out.code))
        self.assertIn("stops: the taken directories need", out.out)
        self.assertFalse(self.exists(POOL + "/var.restored"))
        self.assertNotIn("var_switches", self.state())

    def test_a_shifted_system_id_is_remapped_by_name(self):
        """T-ids: `oomd` is 990 in the backup and 985 here; its files get 985, other numbers stay."""
        self.backup(machine=self.MACHINE, passwd="oomd:x:990:990::/:/sbin/nologin\n", group="oomd:x:990:\n")
        self.put("/usr/lib/passwd", "oomd:x:985:985::/:/sbin/nologin\n")
        self.put("/usr/lib/group", "oomd:x:985:\n")
        runner = self.runner()
        runner.owners.update({self.VAR + "/lib/oomd": (990, 990), self.VAR + "/lib/oomd/state": (990, 4711)})
        out, _ = self.restore(runner, answers=("",), var_take=["lib/oomd"])
        self.assertEqual(out.code, 0, out)
        self.assertIn("2 entries of user oomd: 985 here, was 990", out.out)
        self.assertIn("1 entries of group oomd: 985 here, was 990", out.out)
        restored = POOL + "/var.restored/lib/oomd"
        self.assertEqual((runner.owners[restored], runner.owners[restored + "/state"]), ((985, 985), (985, 4711)))
        self.assertEqual(self.state()["steps"][restore_var.COPY_STEP]["remapped"], 2)

    def test_an_account_missing_here_stops(self):
        self.backup(machine=self.MACHINE, passwd="oomd:x:990:990::/:/sbin/nologin\n", group="")
        runner = self.runner()
        runner.owners[self.VAR + "/lib/oomd/state"] = (990, 0)
        out, _ = self.restore(runner, answers=("",), var_take=["lib/oomd"])
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("accounts that do not exist here: user oomd (990)", str(out.code))
        self.assertFalse(self.exists(POOL + "/var.restored"))

    def test_a_crash_in_the_copy_is_repaired_by_the_rerun(self):
        out, _ = self.restore(self.runner(fail=["cp", "-a", "--reflink=auto"]), answers=("",))
        self.assertIsInstance(out.code, errors.Failure)
        self.assertTrue(self.exists(POOL + "/var.restored"))
        out, asked = self.restore(self.rerun_runner(), answers=("y",))
        self.assertEqual(out.code, 0, out)
        self.assertEqual(asked, ["Apply?", "Reboot now?"])  # the answers were confirmed before the crash
        self.assertEqual(self.taken(), self.DEFAULT)

    def test_after_the_copy_only_the_exchange_is_left(self):
        out, _ = self.restore(self.runner(fail=["mv", "-T", "--exchange"]), answers=("",))
        self.assertIsInstance(out.code, errors.Failure)
        self.assertIn(restore_var.COPY_STEP, self.state()["steps"])
        runner = self.rerun_runner()
        out, asked = self.restore(runner, answers=())
        self.assertEqual(out.code, 0, out)
        self.assertEqual(asked, ["Reboot now?"])
        self.assertNotIn(["cp", "-a"], [c[:2] for c, _ in runner.calls])
        self.assertEqual(self.read(POOL + "/var/usrlocal/bin/hello.sh"), "echo hello\n")

    def test_a_dry_run_shows_the_plan_and_changes_nothing(self):
        runner = self.runner(dry_run=True)
        out, asked = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertEqual(asked, [])
        self.assertIn("B7.copy  copy from the backup into var.restored", out.out)
        self.assertFalse(self.exists(POOL + "/var.restored"))
        self.assertEqual(runner.mutating_calls(), [])


class PhaseCTests(RestoreWorld):
    """B9 and phase C through the command (7.4, 7.7, E.21): the reboot asked for and verified, C1, C2, the report."""
    FLATPAKS = "org.mozilla.firefox\tflathub\tstable\ncom.example.App\tflathub\tstable\nnet.other.Thing\tgone\tstable\n"

    def setUp(self):
        super().setUp()
        self.backup()
        self.put(HOME + "/.smartsnap/capture/flatpak-system.txt", self.FLATPAKS)
        self.rewrite_manifest()

    def rewrite_manifest(self):
        """The bundle again with the Flatpak list in it (the manifest lists every file with its sha256, E.2)."""
        files = {}
        directory = HOME + "/.smartsnap/capture"
        for name in os.listdir(self.path(directory)):
            if name != "manifest.json":
                with open(self.path(directory + "/" + name), "rb") as fh:
                    files[name] = fh.read()
        helpers.write_bundle(self, HOME, files)

    def runner(self, **kw):
        return Fresh(self, pool_mounted=True, **kw)

    def reboot(self, n):
        self.put("/proc/sys/kernel/random/boot_id", "boot-%d\n" % n)

    def through_b(self, runner):
        out, _ = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertIn("Rebooting.", out.out)  # answered yes
        self.assertEqual(self.state()["reboot"]["after"], "B")
        return out

    def test_b9_asks_for_the_reboot_and_the_same_boot_does_nothing_more(self):
        runner = self.runner()
        self.through_b(runner)
        out, asked = self.restore(runner)
        self.assertEqual((out.code, asked), (0, ["Reboot now?"]))  # the question again, nothing else (E.21)
        self.assertIn("Phase B asked for a reboot, and this is still the same boot.", out.out)
        self.assertNotIn("B9", self.state()["steps"])

    def test_after_the_reboot_b9_is_verified_and_phase_c_runs(self):
        runner = self.runner()
        self.through_b(runner)
        self.reboot(2)
        out, asked = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertEqual(self.state()["steps"]["B9"]["verified"], "home and var are the restored subvolumes")
        self.assertIn("C2  install the system Flatpaks of the backup that this system lacks (7.7): 2", out.out)
        self.assertIn("net.other.Thing: its remote gone is not configured here, not installed", out.out)
        self.assertIn(["flatpak", "install", "--system", "--noninteractive", "-y", "flathub", "com.example.App//stable"],
                      runner.mutating_calls())
        self.assertEqual(self.state()["steps"]["C2"]["installed"], ["com.example.App"])
        self.assertEqual(self.state()["steps"]["C1"]["skipped"], "nothing to do")  # B7 took nothing here
        self.assertIn("Report (7.7, C5):\n  failed units:\n    systemctl output", out.out)
        self.assertEqual(asked, ["Take these?"])  # the template of C2: com.example.App is its one item
        self.assertIn("        1 install  com.example.App from flathub, branch stable", out.out)
        self.assertIn("  sudo /run/media/backup/smartsnap/smartsnap install --enable-timers\n"
                      "  sudo umount /run/media/backup && sudo cryptsetup close smartsnap-backup\n"
                      "  sudo smartsnap disk adopt /dev/sda2\n", out.out)

    def test_a_flatpak_that_fails_stops_and_a_rerun_retries(self):
        runner = self.runner()
        self.through_b(runner)
        self.reboot(2)
        runner.flatpak_fails = {"com.example.App"}
        out, _ = self.restore(runner)
        self.assertIsInstance(out.code, errors.Failure)
        self.assertIn("flatpak could not install com.example.App (it needs the network)", str(out.code))
        runner.flatpak_fails = set()
        out, asked = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertEqual(asked, ["Apply?"])  # the template was answered by the run that failed (section 8)
        self.assertIn("C2", self.state()["steps"])

    def install_calls(self, runner):
        return [c for c in runner.mutating_calls() if c[:2] == ["flatpak", "install"]]

    def test_flatpak_skip_presets_the_item(self):
        runner = self.runner()
        self.through_b(runner)
        self.reboot(2)
        out, asked = self.restore(runner, flatpak_skip=["com.example.App"])
        self.assertEqual(out.code, 0, out)
        self.assertEqual(asked, ["Take these?"])
        self.assertIn("        1 skip     com.example.App from flathub, branch stable", out.out)
        self.assertEqual(self.install_calls(runner), [])
        self.assertIn("C2", self.state()["steps"])
        self.assertEqual(self.state()["flatpak_switches"], ["com.example.App"])

    def test_an_item_switched_at_the_question(self):
        runner = self.runner()
        self.through_b(runner)
        self.reboot(2)
        out, asked = self.restore(runner, answers=["n", "1", "", True])
        self.assertEqual(out.code, 0, out)
        self.assertEqual(asked, ["Take these?", "Numbers to switch (1-1), an empty line ends:",
                                 "Numbers to switch (1-1), an empty line ends:", "Apply?"])
        self.assertEqual(self.install_calls(runner), [])
        self.assertEqual(self.state()["flatpak_switches"], ["com.example.App"])

    def test_q_stops_phase_c_without_a_change(self):
        runner = self.runner()
        self.through_b(runner)
        self.reboot(2)
        out, _ = self.restore(runner, answers=["n", "", "q"])
        self.assertIsInstance(out.code, errors.Declined)
        self.assertIn("--flatpak-skip APP", str(out.code))
        self.assertNotIn("C2", self.state()["steps"])
        self.assertNotIn("flatpak_switches", self.state())
        self.assertEqual(self.install_calls(runner), [])

    def test_flatpak_skip_of_an_application_the_backup_lacks_stops(self):
        runner = self.runner()
        self.through_b(runner)
        self.reboot(2)
        out, _ = self.restore(runner, flatpak_skip=["org.not.There"])
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("--flatpak-skip org.not.There: not among the system Flatpaks of the backup", str(out.code))
        self.assertEqual(self.install_calls(runner), [])

    def test_a_mount_that_is_not_the_restored_subvolume_stops(self):
        runner = self.runner()
        self.through_b(runner)
        self.reboot(2)
        runner.subvols[POOL + "/home"]["id"] = 999  # what booted is not what the exchange put there
        out, _ = self.restore(runner)
        self.assertIsInstance(out.code, errors.VerificationError)
        self.assertIn("/var/home is subvolume 999, not the restored", str(out.code))
        self.assertNotIn("B9", self.state()["steps"])

    def test_c2_is_skipped_when_b7_took_lib_flatpak(self):
        runner = self.runner()
        self.through_b(runner)
        state = self.state()
        state["steps"]["B7.copy"] = {"taken": ["lib/flatpak"], "done": "x"}
        self.put(POOL + "/.smartsnap-restore/state.json", json.dumps(state))
        self.reboot(2)
        out, _ = self.restore(runner, flatpak_skip=["com.example.App"])
        self.assertEqual(out.code, 0, out)
        self.assertIn("--flatpak-skip is not applied: B7 took lib/flatpak", out.out)
        self.assertEqual(self.state()["steps"]["C2"]["skipped"], "nothing to do")
        self.assertIn("C1  relabel what B7 took from the backup: restorecon -R /var/lib/flatpak", out.out)
        self.assertNotIn("flatpak", " ".join(" ".join(c) for c in runner.mutating_calls()))


class WhereTheDiskIsTests(RestoreWorld):
    """Section 8: exactly one of --backup-root and --device; --passphrase-file only with --device (E.21)."""

    def call(self, **where):
        args = argparse.Namespace(**dict(dict(backup_root=None, device=None, passphrase_file=None, date=None), **where))
        return helpers.call(restore_system.cmd_restore_system, self.make_ctx(Fresh(self)), args, line=lambda q: None)

    def test_both_or_neither_is_refused(self):
        for where in ({}, {"backup_root": DISK, "device": "/dev/vdz2"}):
            out = self.call(**where)
            self.assertIsInstance(out.code, errors.PreconditionError, where)
            self.assertIn("exactly one of --backup-root", str(out.code))

    def test_a_passphrase_file_needs_the_device(self):
        out = self.call(backup_root=DISK, passphrase_file="/root/pass")
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("--passphrase-file goes with --device", str(out.code))
