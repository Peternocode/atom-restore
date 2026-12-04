"""restore_os.py: phase A of `restore system`, the operating system (spec 7.3, E.21). The phase as the command
runs it, on the fresh system of fresh_system.Fresh, is at the end of this file."""

import helpers
from fresh_system import NVIDIA, POOL_LINE, RESTORE_DISK, Fresh, RestoreWorld

from smartsnap import errors, restore_os

POOL = helpers.POOL


class KargsTests(helpers.TestCase):
    def test_arguments_bound_to_an_installation_are_never_added(self):
        self.assertEqual(restore_os.missing_kargs("root=UUID=old rd.luks.uuid=luks-old quiet x=1", "root=UUID=new quiet"),
                         ["x=1"])

    def test_a_fresh_kinoite_and_a_fresh_bazzite_differ_only_in_what_an_installation_binds(self):
        """M9: two installations by Fedora's installer (another stateroot, `fedora` against `default`, another LUKS
        and root UUID): only what the image of the backup added is missing."""
        kinoite, bazzite = helpers.fixture("kinoite-kargs.txt"), helpers.fixture("fresh-kargs.txt")
        self.assertEqual(restore_os.missing_kargs(kinoite, bazzite), [])
        self.assertEqual(restore_os.missing_kargs(bazzite, kinoite), ["bluetooth.disable_ertm=1"])  # Bazzite's own

    def test_the_tag_of_one_build(self):
        self.assertEqual(restore_os.version_reference(NVIDIA, "44.20261012.1"), NVIDIA + "-44.20261012.1")


# --- Phase A through the command (7.3), on the fresh system of fresh_system.Fresh ----------

class PhaseATests(RestoreWorld):
    def setUp(self):
        super().setUp()
        self.put("/etc/fstab", helpers.fixture("fresh-fstab") + POOL_LINE + "\n")

    def test_the_recorded_arguments_of_the_host_add_nothing_on_a_fresh_system(self):
        # host recording against the fresh one: only ostree, rd.luks.uuid and root differ, all bound to an installation
        runner = Fresh(self, pool_mounted=True)
        out, asked = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertEqual(asked, ["Do this?", "Do this?", "Reboot now?"])  # phase B's, var's, B9's, none for phase A
        self.assertEqual([c for c in runner.mutating_calls() if c[0] == "rpm-ostree"], [])
        self.assertEqual(self.state()["steps"]["A6"]["skipped"], "nothing staged")

    def test_the_command_to_run_again_is_the_one_typed_with_its_choices(self):
        """What the person types after the reboot (7.2): the same disk, the backup chosen by --date, and --reboot."""
        self.backup(kargs=helpers.fixture("rpm-ostree-kargs.txt").strip() + " mitigations=off\n")
        out, _ = self.restore(Fresh(self, pool_mounted=True), answers=(True,), date="2026-11-20", reboot=True)
        self.assertEqual(out.code, 0, out)
        self.assertEqual(self.state()["command"],
                         "atom-restore restore system --backup-root %s --date 2026-11-20 --reboot" % RESTORE_DISK)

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
        self.assertFalse(self.exists(POOL + "/.atom-restore-restore"))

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
        """A2: the same image, or nothing is done."""
        self.backup(reference="ostree-image-signed:docker://ghcr.io/ublue-os/bazzite:stable")
        runner = Fresh(self, pool_mounted=True)
        out, _ = self.restore(runner)
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("ghcr.io/ublue-os/bazzite,", str(out.code))
        self.assertEqual(runner.mutating_calls(), [])

    def test_the_recorded_packages_are_layered_then_a_reboot_is_asked_for(self):
        """A4: only the packages the fresh system lacks, staged with A5 for the one reboot of phase A."""
        self.backup(layered=["htop", "langpacks-ru"])
        runner = Fresh(self, pool_mounted=True)
        out, asked = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertIn("A4  layer the recorded packages: rpm-ostree install --idempotent htop langpacks-ru", out.out)
        self.assertEqual(runner.mutating_calls(),
                         [["rpm-ostree", "install", "--idempotent", "htop", "langpacks-ru"], ["systemctl", "reboot"]])
        self.assertEqual(self.state()["steps"]["A4"]["packages"], ["htop", "langpacks-ru"])
        self.assertEqual(asked, ["Do this?", "Reboot now?"])

    def test_packages_the_fresh_system_already_requests_are_not_layered_again(self):
        self.backup(layered=["htop"])
        runner = Fresh(self, pool_mounted=True)
        runner.layered, runner.staged = ["htop"], NVIDIA  # requested by a deployment staged before the restore
        out, _ = self.restore(runner)
        self.assertNotIn("rpm-ostree install", out.out)
        self.assertEqual([c for c in runner.mutating_calls() if c[:2] == ["rpm-ostree", "install"]], [])

    def test_another_version_is_a_separate_question_and_rebases_to_its_build_tag(self):
        self.backup(version="44.20261001")
        runner = Fresh(self, pool_mounted=True)
        out, asked = self.restore(runner, answers=(True, True))
        self.assertEqual(out.code, 0, out)
        self.assertIn("Go back to the version of the backup", asked[0])
        self.assertEqual(runner.mutating_calls(), [["rpm-ostree", "rebase", NVIDIA + "-44.20261001"]])
        self.assertIn("Reboot now", out.out)

    RECORDED = "sha256:" + "a" * 64

    def rebase_to(self, digest):
        """A3 with the backup's digest recorded, where the tag of the build stages `digest`."""
        self.backup(version="44.20261001", digest=self.RECORDED)
        runner = Fresh(self, pool_mounted=True)
        runner.registry[NVIDIA + "-44.20261001"] = digest
        return runner, self.restore(runner, answers=(True, True))[0]

    def test_the_build_tag_that_names_the_recorded_digest_is_staged(self):
        """3.5, E.21: the tag of a build and the digest the backup recorded name the same content (on the host,
        2026-11-26: `stable-45.20261117.1` and the booted digest)."""
        _, out = self.rebase_to(self.RECORDED)
        self.assertEqual(out.code, 0, out)
        self.assertIn("Reboot now", out.out)

    def test_a_build_tag_that_names_other_content_stops_a3(self):
        runner, out = self.rebase_to("sha256:" + "b" * 64)
        self.assertIsInstance(out.code, errors.VerificationError)
        self.assertIn("the backup recorded " + self.RECORDED, str(out.code))
        self.assertIn("rpm-ostree cleanup -p", str(out.code))
        self.assertEqual(runner.mutating_calls(), [["rpm-ostree", "rebase", NVIDIA + "-44.20261001"]])  # nothing after
        self.assertNotIn("A3", self.state()["steps"])

    def test_a_staged_build_without_a_digest_is_not_taken_for_the_recorded_one(self):
        _, out = self.rebase_to("")
        self.assertIsInstance(out.code, errors.VerificationError)
        self.assertIn("(none shown)", str(out.code))

    def test_declining_the_older_version_keeps_the_installed_one(self):
        self.backup(version="44.20261001")
        runner = Fresh(self, pool_mounted=True)
        out, asked = self.restore(runner, answers=(False, True, True))
        self.assertEqual(out.code, 0, out)
        self.assertEqual(asked[1], "Do this?")  # phase B
        self.assertEqual([c for c in runner.mutating_calls() if c[0] == "rpm-ostree"], [])
        self.assertEqual(self.state()["steps"]["A3"]["skipped"], "nothing to do")
