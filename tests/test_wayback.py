"""wayback.py: step A0, the pinned copy and the lines of return, and C6, the check of the outcome (spec 7.2,
ADR-0106, ADR-0108), through `restore system` on the recorded fresh system (fresh_system.Fresh)."""
import json

import helpers
from fresh_system import Fresh, RestoreWorld

from smartsnap import errors

STATE = helpers.POOL + "/.atom-restore-restore/"
COMMIT = "aa669eff4ea5c1f97c6c816c8d5d2abb5314e9afa3b966c0100e3e65f8040c71"
ORIGIN = "/sysroot/ostree/deploy/default/deploy/%s.1.origin" % COMMIT


class WayBackTests(RestoreWorld):
    def test_the_copy_is_made_and_pinned_before_anything_else_of_the_restore_is_written(self):
        runner = Fresh(self, pool_mounted=True)
        out, asked = self.restore(runner, way_back=False)
        self.assertEqual(out.code, 0, out)
        self.assertEqual(asked[:2], ["Do this?", "Make the copy?"])  # the line of the pool in fstab comes first
        self.assertEqual([c for c in runner.mutating_calls() if c[0] != "mkdir"][:2], [
            ["ostree", "admin", "deploy", "--os=default", "--origin-file=" + ORIGIN, "--karg-proc-cmdline",
             "--retain", "--not-as-default", COMMIT],
            ["ostree", "admin", "pin", "1"]])
        self.assertIn("sudo mv -T --exchange %s/home" % helpers.POOL, out.out)

    def test_declining_the_copy_stops_the_restore(self):
        runner = Fresh(self, pool_mounted=True)
        out, _ = self.restore(runner, answers=(False,), way_back=False)
        self.assertIsInstance(out.code, errors.Declined)
        self.assertEqual(runner.mutating_calls(), [])

    def test_a_deployment_that_waits_for_the_next_boot_stops_before_the_copy(self):
        runner = Fresh(self, pool_mounted=True)
        runner.staged = "ostree-image-signed:docker://ghcr.io/ublue-os/bazzite-nvidia-open:stable"
        out, _ = self.restore(runner, way_back=False)
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("restart first", str(out.code))
        self.assertEqual(runner.mutating_calls(), [])

    def test_the_outcome_is_said_and_written_after_the_last_reboot(self):
        self.put("/proc/sys/kernel/random/boot_id", "boot-1\n")
        self.put("/etc/passwd", self.read("/etc/passwd"))
        runner = Fresh(self, pool_mounted=True)
        first, _ = self.restore(runner)
        self.assertEqual(first.code, 0, first)
        # before the restart: how to hold the menu, and the entry of the copy by its number in the list
        self.assertIn("press the Up arrow", first.out.split("Keep these lines")[1])
        self.assertIn("(ostree:1), the pinned copy", first.out.split("Keep these lines")[1])
        self.assertIn("sudo ostree admin set-default 1", first.out)  # else the last restart leaves the copy
        self.put("/proc/sys/kernel/random/boot_id", "boot-2\n")
        out, _ = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertIn("Outcome (C6):", out.out)
        self.assertIn("graphical login: ok, reached", out.out)
        self.assertIn("failed units: ok, none new", out.out)
        self.assertIn("are not checked", out.out)
        written = json.loads(self.read(STATE + "outcome.json"))
        self.assertEqual([c["name"] for c in written["checks"]], ["graphical login", "failed units", "home"])
        self.assertEqual(written["copy"], "default-%s.2" % COMMIT)
