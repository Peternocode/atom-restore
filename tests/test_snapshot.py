import json
import os
import unittest

import helpers
from helpers import FakeRunner, World, capture_rules, recorded_ctx
from smartsnap import errors, snapshot

CONF = "/etc/atom-restore/btrbk.conf"


class SnapshotWorld(World):
    def setUp(self):
        super().setUp()
        self.put(CONF, "# generated\n")
        self.state_path = self.path("/var/lib/atom-restore/state.json")
        self.bundle = self.path("/var/home/.atom-restore/capture")

    def ctx(self, btrbk=(0, "", ""), **over):
        runner = FakeRunner(capture_rules(**over) + [(["btrbk", "-c"], *btrbk)])
        return recorded_ctx(self, runner), runner

    def state(self):
        with open(self.state_path) as fh:
            return json.load(fh)


class CaptureTests(SnapshotWorld):
    def test_the_bundle_is_written_into_home_where_the_snapshot_takes_it(self):
        ctx, _ = self.ctx()
        result = helpers.call(snapshot.capture_now, ctx)
        self.assertEqual(result.code[0], "written")
        self.assertTrue(os.path.exists(os.path.join(self.bundle, "manifest.json")))
        self.assertEqual(helpers.call(snapshot.capture_now, ctx).code[0], "unchanged")

    def test_warnings_go_to_stderr_and_are_counted(self):
        ctx, _ = self.ctx(**{"fp-user": (1, "", "no installation")})
        result = helpers.call(snapshot.capture_now, ctx)
        shown = [line for line in result.err.splitlines() if line.startswith("warning:")]
        self.assertIn("warning: flatpak user list not available", result.err)
        self.assertEqual(result.code[1], len(shown))


class BtrbkTests(SnapshotWorld):
    def test_one_group_of_the_one_config(self):
        ctx, runner = self.ctx(btrbk=(0, "snapshot: home-savepoint.20261120T1200\n", ""))
        result = helpers.call(snapshot.btrbk, ctx, "snapshot", "savepoint")
        self.assertEqual(runner.mutating_calls(), [["btrbk", "-c", CONF, "snapshot", "savepoint"]])
        self.assertIn("home-savepoint.20261120T1200", result.out)  # what btrbk said is shown

    def test_options_go_before_the_verb(self):
        ctx, runner = self.ctx()
        helpers.call(snapshot.btrbk, ctx, "snapshot", "savepoint", options=("--preserve",))
        self.assertEqual(runner.mutating_calls(), [["btrbk", "-c", CONF, "--preserve", "snapshot", "savepoint"]])

    def test_a_failure_names_the_command_and_quotes_btrbk(self):
        ctx, _ = self.ctx(btrbk=(2, "", "ERROR: cannot create snapshot\n"))
        exc = helpers.call(snapshot.btrbk, ctx, "run", "mirror").code
        self.assertIsInstance(exc, errors.Failure)
        self.assertIn("btrbk run mirror failed (exit 2)", str(exc))
        self.assertIn("cannot create snapshot", str(exc))

    def test_without_install_there_is_no_config(self):
        os.remove(self.path(CONF))
        ctx, _ = self.ctx()
        exc = helpers.call(snapshot.require_btrbk_conf, ctx).code
        self.assertIsInstance(exc, errors.PreconditionError)
        self.assertIn("atom-restore install", str(exc))


class RecordTests(SnapshotWorld):
    def test_the_mirror_snapshot_is_recorded_with_the_pool_usage(self):
        ctx, _ = self.ctx()
        snapshot.record_local(ctx, "2026-11-20T10:00:00Z", "written", 2)
        local = self.state()["local"]
        self.assertEqual((local["last_success"], local["bundle"], local["warnings"]), ("2026-11-20T10:00:00Z", "written", 2))
        self.assertIsInstance(local["pool_used_bytes"], int)
        self.assertIsInstance(local["pool_free_bytes"], int)

    def test_the_fields_of_the_hourly_snapshot_are_dropped(self):
        self.put("/var/lib/atom-restore/state.json", json.dumps({"format": 2, "targets": {}, "local": {
            "last_attempt": "x", "last_ok": False, "last_error": "old", "last_success": "y"}}))
        ctx, _ = self.ctx()
        snapshot.record_local(ctx, "2026-11-20T10:00:00Z", "unchanged", 0)
        self.assertFalse({"last_attempt", "last_ok", "last_error"} & set(self.state()["local"]))


if __name__ == "__main__":
    unittest.main()
