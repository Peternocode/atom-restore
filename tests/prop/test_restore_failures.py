"""The sweep of failing commands on the doubles (ADR-0120, item 1): each distinct command of the restore, a read or a
change, returns an error once; the restore must end with an exit code of section 8 and no exception, and run again with
every answer yes, through the reboots, must reach what the uninterrupted run reaches. A run that ends with 0 after a
failure must also have reached it: a failed read taken for "nothing there" is a dead end that no message shows."""
import helpers
from fresh_system import Fresh
from restore_chain import ASKING, BOOT_ID, Reference, finished, go, machine

# Dead ends this sweep found (2026-12-12) and the user has not decided on: the command that fails, and what comes of it.
# The test says when one no longer is a dead end, so that the row goes.
FOUND = {
    ("btrfs", "subvolume", "show", "/var/mnt/btr_pool/home"):
        "B5 records the id of `home` as null; the old home stays as home.restored, not under its kept name, and the step is verified",
    ("btrfs", "subvolume", "show", "/var/mnt/btr_pool/var"): "the same for `var` (B7)",
    ("flatpak", "remotes", "--system", "--columns=name"):
        "C2 takes the failed list of remotes for none: nothing is installed, and the run ends with 0",
}


class FailingCommands(helpers.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ref = Reference.get()

    @classmethod
    def tearDownClass(cls):
        Reference.release()

    def test_a_command_that_fails_once_does_not_end_in_a_dead_end(self):
        first = {}
        for k, argv in enumerate(self.ref.calls):
            first.setdefault(argv, k)
        for argv, k in first.items():
            with self.subTest(command=" ".join(argv)):
                world = machine()
                self.addCleanup(world.doCleanups)
                runner = Fresh(world, pool_mounted=True)
                runner.fail_at = k
                runs = go(world, runner, **ASKING)  # no exception escapes
                if not (runs[-1][0] == 0 and finished(world)):
                    world.put(BOOT_ID, "boot-99\n")
                    go(world, runner, **ASKING)
                left = self.ref.reached_by(world, runner)
                if argv in FOUND:
                    self.assertNotEqual(left, [], "no longer a dead end: take it out of FOUND (%s)" % FOUND[argv])
                else:
                    self.assertEqual(left, [])
