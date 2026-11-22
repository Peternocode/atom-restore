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
