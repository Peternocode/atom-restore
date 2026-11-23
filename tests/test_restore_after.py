"""restore_after.py: phase C (spec 7.7, E.21). The steps through the command are in test_restore_system.PhaseCTests."""
import helpers
from smartsnap import restore_after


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
        lines = restore_after.c4_lines(self.make_ctx(runner), "/run/smartsnap/restore", "/dev/vdz2")
        self.assertEqual(lines[1:], [
            "  sudo mkdir -p /run/media/backup && sudo cryptsetup open /dev/vdz2 smartsnap-backup && "
            "sudo mount /dev/mapper/smartsnap-backup /run/media/backup",
            "  sudo /run/media/backup/smartsnap/smartsnap install --enable-timers",
            "  sudo umount /run/media/backup && sudo cryptsetup close smartsnap-backup",
            "  sudo smartsnap disk adopt /dev/vdz2",
            "  sudo smartsnap send      (its first transfer of home is incremental)"])
        self.assertEqual(runner.calls, [])
