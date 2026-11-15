import json
import os
import unittest
from unittest import mock

import helpers
from helpers import FakeRunner, World, capture_rules, recorded_ctx
from smartsnap import cli, errors, snapshot

BTRBK_OK = (0, "snapshot: home.20261115T1100\nsnapshot: var.20261115T1100\n", "")


class SnapshotTests(World):
    def setUp(self):
        super().setUp()
        self.put("/etc/smartsnap/btrbk-local.conf", "# generated\n")
        self.state_path = self.path("/var/lib/smartsnap/state.json")
        self.bundle = self.path("/var/home/.smartsnap/capture")

    def runner(self, btrbk=BTRBK_OK, dry=False, **over):
        return FakeRunner(capture_rules(**over) + [(["btrbk", "-c"], *btrbk)], dry_run=dry)

    def run_snapshot(self, runner=None, *argv):
        runner = runner or self.runner()
        args = cli.build_parser().parse_args(["snapshot"] + list(argv))
        code, out, err = helpers.call(snapshot.cmd_snapshot, recorded_ctx(self, runner), args)
        return code, out, err, runner

    def state(self):
        with open(self.state_path) as fh:
            return json.load(fh)

    def test_capture_first_then_btrbk_run(self):
        code, out, _, runner = self.run_snapshot()
        self.assertEqual(code, 0)
        names = [c[0] for c, _ in runner.calls]
        self.assertLess(names.index("tar"), names.index("btrbk"))
        btrbk = [(c, m) for c, m in runner.calls if c[0] == "btrbk"]
        self.assertEqual(btrbk, [(["btrbk", "-c", "/etc/smartsnap/btrbk-local.conf", "run"], True)])
        self.assertIn("snapshot: home.20261115T1100", out)  # what btrbk said is shown
        self.assertIn("snapshot: done", out)
        self.assertTrue(os.path.exists(os.path.join(self.bundle, "manifest.json")))

    def test_the_result_is_recorded(self):
        self.run_snapshot()
        local = self.state()["local"]
        self.assertEqual((local["last_ok"], local["last_error"], local["bundle"]), (True, None, "written"))
        self.assertEqual(local["last_attempt"], local["last_success"])
        self.assertEqual(local["last_attempt"], "2026-11-15T10:00:00Z")
        self.assertIsInstance(local["pool_used_bytes"], int)
        self.assertIsInstance(local["pool_free_bytes"], int)
        self.assertEqual(self.state()["version"], 1)

    def test_an_unchanged_bundle_is_not_rewritten_and_is_reported(self):
        self.run_snapshot()
        before = os.stat(os.path.join(self.bundle, "etc.tar")).st_ino
        _, out, _, _ = self.run_snapshot()
        self.assertEqual(os.stat(os.path.join(self.bundle, "etc.tar")).st_ino, before)
        self.assertIn("capture bundle: unchanged", out)
        self.assertEqual(self.state()["local"]["bundle"], "unchanged")

    def test_without_install_nothing_runs(self):
        os.remove(self.path("/etc/smartsnap/btrbk-local.conf"))
        exc, _, _, runner = self.run_snapshot()
        self.assertIsInstance(exc, errors.PreconditionError)
        self.assertIn("smartsnap install", str(exc))
        self.assertEqual(runner.calls, [])
        self.assertFalse(os.path.exists(self.state_path))

    def test_btrbk_failure_is_reported_and_recorded(self):
        exc, _, _, _ = self.run_snapshot(self.runner(btrbk=(2, "", "ERROR: cannot create snapshot\n")))
        self.assertIsInstance(exc, errors.Failure)
        self.assertEqual(exc.exit_code, 1)
        self.assertIn("btrbk failed (exit 2)", str(exc))
        self.assertIn("cannot create snapshot", str(exc))
        local = self.state()["local"]
        self.assertFalse(local["last_ok"])
        self.assertIn("cannot create snapshot", local["last_error"])

    def test_a_failure_keeps_the_last_success(self):
        self.run_snapshot()
        success = self.state()["local"]["last_success"]
        later = mock.patch.object(snapshot, "_stamp", lambda ctx: "2026-11-15T11:00:00Z")
        with later:
            self.run_snapshot(self.runner(btrbk=(2, "", "boom")))
        local = self.state()["local"]
        self.assertEqual((local["last_success"], local["last_attempt"]), (success, "2026-11-15T11:00:00Z"))
        self.assertFalse(local["last_ok"])

    def test_a_failed_capture_stops_before_btrbk_and_is_recorded(self):
        exc, _, _, runner = self.run_snapshot(self.runner(status=(1, "", "rpm-ostree: no")))
        self.assertIsInstance(exc, errors.Failure)
        self.assertFalse([c for c, _ in runner.calls if c[0] == "btrbk"])
        self.assertFalse(self.state()["local"]["last_ok"])

    def test_capture_warnings_go_to_stderr_and_are_counted(self):
        _, _, err, _ = self.run_snapshot(self.runner(**{"fp-user": (1, "", "no installation")}))
        self.assertIn("warning: flatpak user list not available", err)
        shown = [l for l in err.splitlines() if l.startswith("warning:")]
        self.assertGreaterEqual(len(shown), 1)
        self.assertEqual(self.state()["local"]["warnings"], len(shown))

    def test_dry_run_changes_nothing_and_asks_btrbk_for_a_dry_run(self):
        runner = self.runner(dry=True)
        code, out, _, _ = self.run_snapshot(runner, "--dry-run")
        self.assertEqual(code, 0)
        btrbk = [(c, m) for c, m in runner.calls if c[0] == "btrbk"]
        self.assertEqual(btrbk, [(["btrbk", "-c", "/etc/smartsnap/btrbk-local.conf", "dryrun"], False)])
        self.assertFalse(os.path.exists(self.bundle))
        self.assertFalse(os.path.exists(self.state_path))
        self.assertIn("would write", out)
        self.assertIn("dry run: nothing was changed", out)

    def test_a_failure_in_a_dry_run_is_not_recorded(self):
        runner = self.runner(btrbk=(2, "", "boom"), dry=True)
        exc, _, _, _ = self.run_snapshot(runner, "--dry-run")
        self.assertIsInstance(exc, errors.Failure)
        self.assertFalse(os.path.exists(self.state_path))

    def test_failing_to_record_does_not_hide_the_real_error(self):
        os.makedirs(os.path.dirname(self.state_path))
        os.makedirs(self.state_path)  # a directory where the file should be: every write fails
        exc, _, _, _ = self.run_snapshot(self.runner(btrbk=(2, "", "the real error")))
        self.assertIsInstance(exc, errors.Failure)
        self.assertIn("the real error", str(exc))

    def test_profile(self):
        args = cli.build_parser().parse_args(["snapshot"])
        self.assertIs(args.profile, cli.SNAPSHOT)
        self.assertEqual(cli.SNAPSHOT["lock_wait"], 600)
        self.assertTrue(cli.SNAPSHOT["lock"] and cli.SNAPSHOT["preflight"] and cli.SNAPSHOT["config"])


if __name__ == "__main__":
    unittest.main()
