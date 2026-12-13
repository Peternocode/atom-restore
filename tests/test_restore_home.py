"""restore_home.py: the steps of `home` (7.4, E.21); the whole phase is in test_restore_system.py."""

import helpers
from fresh_system import POOL_LINE, Fresh, RestoreWorld
from fresh_system import RESTORE_HOME as HOME

from smartsnap import restore_home

POOL = helpers.POOL


class SteamManifestTests(RestoreWorld):
    def setUp(self):
        super().setUp()
        self.put("/etc/fstab", helpers.fixture("fresh-fstab") + POOL_LINE + "\n")

    def test_the_steam_manifests_of_an_excluded_common_are_found_and_nothing_else(self):
        """ADR-0136 (Q47): only `appmanifest_*.acf` beside an excluded `steamapps/common`."""
        lib = "tester/.local/share/Steam/steamapps"
        for name in ("appmanifest_10.acf", "appmanifest_20.acf", "libraryfolders.vdf"):
            self.put(POOL + "/home.restored/%s/%s" % (lib, name), "x")
        self.put(POOL + "/home.restored/tester/other/appmanifest_30.acf", "x")
        ctx = self.make_ctx(Fresh(self, pool_mounted=True))
        entries = [{"path": lib + "/common"}, {"path": "tester/.cache"}]
        base = POOL + "/home.restored/" + lib
        self.assertEqual(restore_home.steam_manifests(ctx, POOL + "/home.restored", entries),
                         [base + "/appmanifest_10.acf", base + "/appmanifest_20.acf"])
        self.assertEqual(restore_home.steam_manifests(ctx, POOL + "/home.restored", entries[1:]), [])

    def test_the_steam_manifests_of_games_that_are_not_in_the_backup_are_dropped_at_b4(self):
        """ADR-0136 (Q47): the library is listed as installed by its manifests, so they go with the files that are not
        backed up; the other files of `steamapps` stay."""
        lib = "tester/.local/share/Steam/steamapps"
        steam = {"subvolume": "home", "path": lib + "/common", "id": 280, "nocow": False, "uid": 1000, "gid": 1000,
                 "mode": 0o755}
        self.backup(subvolumes=[steam])
        for name in ("appmanifest_10.acf", "libraryfolders.vdf"):
            self.put(HOME + "/%s/%s" % (lib, name), "x")
        runner = Fresh(self, pool_mounted=True)
        out, _ = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertIn("drop the Steam manifests (appmanifest_*.acf)", out.out)
        self.assertFalse(self.exists(POOL + "/home/%s/appmanifest_10.acf" % lib))
        self.assertTrue(self.exists(POOL + "/home/%s/libraryfolders.vdf" % lib))
        self.assertTrue(self.exists(POOL + "/home/%s/common/NOT-BACKED-UP.txt" % lib))
        self.assertTrue(self.exists(HOME + "/%s/appmanifest_10.acf" % lib))  # the backup itself is not changed
