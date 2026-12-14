"""restore_after.py: phase C (spec 7.7, E.21). The steps through the command are at the end of this file (PhaseCTests)."""
import json
import os

import fuzz
import helpers
from fresh_system import RESTORE_HOME as HOME
from fresh_system import Fresh, RestoreWorld

from smartsnap import errors, restore_after

POOL = helpers.POOL


class FlatpakListTests(helpers.TestCase):
    def test_the_recorded_list(self):
        """`flatpak-system.txt` as `capture` wrote it on the development machine (5.4)."""
        apps = restore_after.parse_flatpak_list(helpers.fixture("flatpak-system.txt"))
        self.assertEqual(apps[0], restore_after.Flatpak("com.github.Matoking.protontricks", "flathub", "stable"))
        self.assertEqual(len(apps), len(helpers.fixture("flatpak-system.txt").strip().splitlines()))

    def test_blank_and_short_lines_are_skipped(self):
        self.assertEqual(restore_after.parse_flatpak_list("\nonly-a-name\na\tr\tb\n"), [restore_after.Flatpak("a", "r", "b")])


class C4Tests(helpers.World):
    def test_with_device_the_lines_open_the_disk_the_run_closed(self):
        """E.21: `--device` closes the disk at the end of the run, so C4 opens it again first, then goes on as for a
        disk opened by hand; nothing is asked of the system for it."""
        runner = helpers.FakeRunner([])
        lines = restore_after.c4_lines(self.make_ctx(runner), "/run/atom-restore/restore", "/dev/vdz2")
        self.assertEqual(lines[1:], [
            "  sudo mkdir -p /run/media/backup && sudo cryptsetup open /dev/vdz2 atom-restore-backup && "
            "sudo mount /dev/mapper/atom-restore-backup /run/media/backup",
            "  sudo /run/media/backup/atom-restore/atom-restore install --enable-timers",
            "  sudo umount /run/media/backup && sudo cryptsetup close atom-restore-backup",
            "  sudo atom-restore disk adopt /dev/vdz2",
            "  sudo atom-restore send      (its first transfer of home is incremental)"])
        self.assertEqual(runner.calls, [])


    def test_a_disk_opened_by_hand_is_named_by_the_file_system_that_holds_the_backup_root(self):
        """F4 of the review of M17: the backup root need not be a mount point, and a btrfs mount of a subvolume
        carries `[subvolume]` in its source; the lines still name the mapping and the LUKS device."""
        inverse = helpers.lsblk_out(helpers.node("/dev/mapper/luks-a", "crypt", fstype="btrfs", children=[
            helpers.node("/dev/sdb2", fstype="crypto_LUKS")]))
        runner = helpers.FakeRunner([(["findmnt", "-n", "-o", "SOURCE", "--target", "/run/media/backup"], 0,
                                      "/dev/mapper/luks-a[/top]\n", ""), (["lsblk"], 0, inverse, "")])
        lines = restore_after.c4_lines(self.make_ctx(runner), "/run/media/backup")
        self.assertIn("  sudo umount /run/media/backup && sudo cryptsetup close luks-a", lines)
        self.assertIn("  sudo atom-restore disk adopt /dev/sdb2", lines)


# --- B9 and phase C through the command (7.4, 7.7), on the fresh system of fresh_system.Fresh ----------

class PhaseCTests(RestoreWorld):
    """B9 and phase C through the command (7.4, 7.7, E.21): the reboot asked for and verified, C1, C2, the report."""
    FLATPAKS = "org.mozilla.firefox\tflathub\tstable\ncom.example.App\tflathub\tstable\nnet.other.Thing\tgone\tstable\n"

    def setUp(self):
        super().setUp()
        self.backup()
        self.put(HOME + "/.atom-restore/capture/flatpak-system.txt", self.FLATPAKS)
        self.rewrite_manifest()

    def rewrite_manifest(self):
        """The bundle again with the Flatpak list in it (the manifest lists every file with its sha256, E.2)."""
        files = {}
        directory = HOME + "/.atom-restore/capture"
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
        self.assertEqual((out.code, asked), (0, []))  # nothing is asked again: the reboot is part of `Apply?` (ADR-0132)
        self.assertIn("Rebooting.", out.out)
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
        self.assertEqual(self.state()["steps"]["C1"]["found"], "already in place")  # the labels came right
        self.assertIn("Report (7.7, C5):\n  failed units:\n    systemctl output", out.out)
        self.assertEqual(asked, [])  # the template of C2 is printed, not asked (ADR-0132)
        self.assertIn("These are applied as printed", out.out)
        self.assertIn("        1 install  com.example.App from flathub, branch stable", out.out)
        self.assertIn("  sudo /run/media/backup/atom-restore/atom-restore install --enable-timers\n"
                      "  sudo umount /run/media/backup && sudo cryptsetup close atom-restore-backup\n"
                      "  sudo atom-restore disk adopt /dev/sda2\n", out.out)

    def test_the_whole_difference_before_once_and_after_phase_c_as_the_report(self):
        """7.8: before the first question of the restore, once, and again after phase C; every line in a file."""
        runner = self.runner()
        first = self.through_b(runner)
        before = first.out.index("The difference between the backup and this system, before the restore (7.8):")
        self.assertLess(before, first.out.index("Phase B, the data:"))
        self.reboot(2)
        out, _ = self.restore(runner)
        self.assertIn("The difference before the restore, line by line: %s/.atom-restore-restore/difference-before.txt"
                      % POOL, out.out)
        self.assertGreater(out.out.index("The difference between the backup and the restored system (7.8):"),
                           out.out.index("Report (7.7, C5):"))
        after = json.loads(self.read(POOL + "/.atom-restore-restore/difference-after.json"))
        self.assertEqual(after["when"], "after")
        self.assertEqual(sorted(self.state()["difference"]), ["after", "before"])

    def test_a_flatpak_that_finds_the_disk_full_is_not_blamed_on_the_network(self):
        runner = self.runner()
        self.through_b(runner)
        self.reboot(2)
        runner.flatpak_fails = {"com.example.App"}
        runner.flatpak_error = "error: Not enough disk space to complete this operation"
        out, _ = self.restore(runner)
        self.assertIsInstance(out.code, errors.Failure)
        self.assertIn("ran out of space on /var/lib/flatpak", str(out.code))
        self.assertNotIn("network", str(out.code))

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
        self.assertEqual(asked, [])  # the go-ahead of the first run holds
        self.assertIn("C2", self.state()["steps"])

    def install_calls(self, runner):
        return [c for c in runner.mutating_calls() if c[:2] == ["flatpak", "install"]]

    def test_flatpak_skip_presets_the_item(self):
        runner = self.runner()
        self.through_b(runner)
        self.reboot(2)
        out, asked = self.restore(runner, flatpak_skip=["com.example.App"])
        self.assertEqual(out.code, 0, out)
        self.assertEqual(asked, [])
        self.assertIn("        1 skip     com.example.App from flathub, branch stable", out.out)
        self.assertEqual(self.install_calls(runner), [])
        self.assertIn("C2", self.state()["steps"])
        self.assertEqual(self.state()["flatpak_switches"], ["com.example.App"])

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

    def test_c2_stops_when_the_remotes_cannot_be_read_and_installs_nothing(self):
        """ADR-0123: a failed `flatpak remotes` is not "no remotes" (nothing was installed and the phase ended with 0)."""
        runner = self.runner()
        self.through_b(runner)
        self.reboot(2)
        runner.fail = ["flatpak", "remotes", "--system"]
        out, _ = self.restore(runner)
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("cannot read the system Flatpaks: `flatpak remotes --system --columns=name` failed", str(out.code))
        self.assertNotIn("C2", self.state()["steps"])
        self.assertEqual([c for c in runner.mutating_calls() if c[0] == "flatpak"], [])
        runner.fail = None
        out, _ = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertEqual(self.state()["steps"]["C2"]["installed"], ["com.example.App"])

    def test_c1_relabels_what_b7_took_and_checks_it(self):
        """C1 applied (found by mutation testing, M10: no test reached its apply, every run found the labels clean)."""
        runner = self.runner()
        self.through_b(runner)
        self.reboot(2)
        runner.unlabeled = "Would relabel /var/lib/flatpak/repo from user_tmp_t to var_lib_t\n"
        runner.restorecon = []
        out, _ = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertIn("C1  relabel the var of the backup: restorecon -R -x /var", out.out)
        self.assertIn(["restorecon", "-R", "-x", "/var"], runner.mutating_calls())
        self.assertEqual(self.state()["steps"]["C1"]["relabelled"], ["/var"])
        self.assertEqual(runner.restorecon[-1], ["restorecon", "-n", "-R", "-x", "-v", "/var"])

    def test_c1_passes_over_the_labels_restorecon_leaves_to_their_owner(self):
        """The line as the restored host printed it for a file of a container (2026-12-14): C1 failed on it."""
        runner = self.runner()
        self.through_b(runner)
        self.reboot(2)
        runner.unlabeled = ("/var/lib/containers/storage/overlay/bca6/diff/etc not reset as customized by admin to "
                            "system_u:object_r:container_file_t:s0:c1022,c1023\n")
        runner.relabel_fixes = False
        out, _ = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertIn("C1", self.state()["steps"])

    def test_c1_fails_when_the_labels_stay_wrong(self):
        runner = self.runner()
        self.through_b(runner)
        self.reboot(2)
        runner.unlabeled, runner.relabel_fixes = "Would relabel /var/lib/flatpak/repo\n", False
        out, _ = self.restore(runner)
        self.assertIsInstance(out.code, errors.VerificationError)
        self.assertIn("1 left, the first: Would relabel /var/lib/flatpak/repo", str(out.code))
        self.assertNotIn("C1", self.state()["steps"])

    def test_c1_without_selinux_relabels_nothing(self):
        runner = self.runner()
        self.through_b(runner)
        state = self.state()
        state["steps"]["B7.copy"] = {"taken": ["lib/flatpak"], "done": "x"}
        self.put(POOL + "/.atom-restore-restore/state.json", json.dumps(state))
        self.reboot(2)
        runner.selinux = False
        out, _ = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertIn("C1", self.state()["steps"])
        self.assertEqual(runner.restorecon, [])

    def test_c2_is_skipped_when_b7_brought_lib_flatpak(self):
        runner = self.runner()
        self.through_b(runner)
        state = self.state()
        state["steps"]["B7.copy"]["flatpak_from_backup"] = True  # the backup had lib/flatpak, and it was not kept
        self.put(POOL + "/.atom-restore-restore/state.json", json.dumps(state))
        self.reboot(2)
        out, _ = self.restore(runner, flatpak_skip=["com.example.App"])
        self.assertEqual(out.code, 0, out)
        self.assertIn("--flatpak-skip is not applied: B7 brought the backup's lib/flatpak", out.out)
        self.assertEqual(self.state()["steps"]["C2"]["skipped"], "nothing to do")
        self.assertNotIn("flatpak", " ".join(" ".join(c) for c in runner.mutating_calls()))


class FuzzTests(fuzz.ModuleRows, helpers.TestCase):
    module = "restore_after"
