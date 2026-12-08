"""wayback.py: step A0, the pinned copy and the lines of return, and C6, the check of the outcome (spec 7.2,
ADR-0106, ADR-0108), through `restore system` on the recorded fresh system (fresh_system.Fresh)."""
import json
import os
import sys
import types
from unittest import mock

import helpers
from fresh_system import Fresh, RestoreWorld

from smartsnap import errors, wayback

sys.path.insert(0, os.path.join(helpers.ROOT, "vmtests"))
import scenario  # noqa: E402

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

class ReturnLines(helpers.TestCase):
    def test_the_steps_are_numbered_one_after_another(self):
        """Found by the dry run on the host, 2026-12-08: home and var were both step 3."""
        for state, last in (({}, "5. restart"), ({"exchange_home": {"aside": "/p/home.old"}}, "4. restart")):
            with self.subTest(state=state):
                ctx = types.SimpleNamespace(cfg=types.SimpleNamespace(pool="/p"))
                lines = wayback.return_lines(ctx, types.SimpleNamespace(state=state))
                numbers = [line.strip().split(".", 1)[0] for line in lines if line.strip()[:1].isdigit()]
                self.assertEqual(numbers, [str(n) for n in range(1, len(numbers) + 1)])
                self.assertEqual(lines[-1].strip(), last)


class FollowedByTheVMTest(helpers.TestCase):
    def test_the_vm_test_reads_the_commands_and_the_entry_from_what_is_printed(self):
        copy = {"id": "c"}
        state = {"wayback": {"copy": "c"}, "exchange_home": {"aside": "/p/home.old"}, "exchange_var": {"aside": "/p/var.old"}}
        ctx = types.SimpleNamespace(cfg=types.SimpleNamespace(pool="/p"))
        with mock.patch.object(wayback, "deployments", lambda _: [{"id": "new"}, {"id": "old"}, copy]):
            printed = "\r\n".join(wayback.return_lines(ctx, types.SimpleNamespace(state=state)))
        self.assertEqual(scenario.way_back(printed + "\r\nuntil you unpin it: sudo ostree admin pin --unpin 2\r\n"), (
            ["ostree admin set-default 2", "mv -T --exchange /p/home /p/home.old",
             "mv -T --exchange /p/var /p/var.old"], 2))
