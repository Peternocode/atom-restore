import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

from helpers import FakeRunner
from smartsnap import cli, errors, lock, snapshot, state
from test_capture import build_host, make_ctx, rules as capture_rules

BTRBK_OK = (0, "snapshot: home.20261115T1100\nsnapshot: var.20261115T1100\n", "")


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name
        self.host = build_host(self.tmp)
        self.conf = os.path.join(self.tmp, "etc", "smartsnap", "btrbk-local.conf")
        os.makedirs(os.path.dirname(self.conf))
        with open(self.conf, "w") as fh:
            fh.write("# generated\n")
        self.state_path = os.path.join(self.tmp, "var", "lib", "smartsnap", "state.json")
        self.bundle = os.path.join(self.tmp, "var", "home", ".smartsnap", "capture")

    def tearDown(self):
        self._tmp.cleanup()

    def runner(self, btrbk=BTRBK_OK, dry=False, **over):
        return FakeRunner(capture_rules(**over) + [(["btrbk", "-c"], *btrbk)], dry_run=dry)

    def run_snapshot(self, runner=None, *argv):
        runner = runner or self.runner()
        ctx = make_ctx(self.host, runner)
        args = cli.build_parser().parse_args(["snapshot"] + list(argv))
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = snapshot.cmd_snapshot(ctx, args)
            except errors.SmartsnapError as exc:
                return exc, out.getvalue(), err.getvalue(), runner
        return code, out.getvalue(), err.getvalue(), runner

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
        os.remove(self.conf)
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


class StateTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self._tmp.name, "var", "lib", "smartsnap", "state.json")

    def tearDown(self):
        self._tmp.cleanup()

    def test_missing_file_is_an_empty_state(self):
        self.assertEqual(state.load_state(self.path), {"version": 1, "local": {}, "targets": {}})

    def test_update_creates_directory_and_keeps_other_entries(self):
        state.update_state(self.path, lambda s: s["local"].update(last_ok=True))
        state.update_state(self.path, lambda s: s["targets"].update({"uuid-a": {"name": "disk-a"}}))
        got = state.load_state(self.path)
        self.assertEqual((got["local"], got["targets"]), ({"last_ok": True}, {"uuid-a": {"name": "disk-a"}}))
        self.assertEqual(os.listdir(os.path.dirname(self.path)), ["state.json"])  # no temporary file left
        self.assertEqual(os.stat(self.path).st_mode & 0o7777, 0o644)

    def test_a_damaged_file_is_set_aside_and_a_new_one_started(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "w") as fh:
            fh.write("{ not json")
        self.assertEqual(state.load_state(self.path)["local"], {})
        with open(self.path + ".damaged") as fh:
            self.assertEqual(fh.read(), "{ not json")

    def test_wrong_shape_or_version_counts_as_damaged(self):
        os.makedirs(os.path.dirname(self.path))
        for text in ('[]', '{"version": 99, "local": {}, "targets": {}}', '{"version": 1, "local": 5, "targets": {}}'):
            with open(self.path, "w") as fh:
                fh.write(text)
            self.assertEqual(state.load_state(self.path), state.empty_state(), text)

    def test_a_mutation_that_raises_writes_nothing(self):
        state.update_state(self.path, lambda s: s["local"].update(a=1))

        def bad(s):
            s["local"]["a"] = 2
            raise RuntimeError("no")
        with self.assertRaises(RuntimeError):
            state.update_state(self.path, bad)
        self.assertEqual(state.load_state(self.path)["local"], {"a": 1})


class LockWaitTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self._tmp.name, "smartsnap.lock")

    def tearDown(self):
        self._tmp.cleanup()

    def test_without_waiting_a_busy_lock_is_refused_at_once(self):
        with lock.exclusive(self.path, "exclude add"):
            with self.assertRaises(errors.PreconditionError) as cm:
                with lock.exclusive(self.path, "snapshot"):
                    pass
        self.assertIn("exclude add", str(cm.exception))
        self.assertNotIn("did not finish", str(cm.exception))

    def test_waiting_takes_the_lock_when_it_is_released(self):
        holder = contextlib.ExitStack()
        holder.enter_context(lock.exclusive(self.path, "exclude add"))
        sleeps = []

        def sleep(seconds):
            sleeps.append(seconds)
            holder.close()  # the first command finishes while the second waits

        now = [0.0]
        with lock.exclusive(self.path, "snapshot", wait=600, _sleep=sleep, _clock=lambda: now[0]):
            with open(self.path) as fh:
                self.assertIn("snapshot", fh.read())  # the file names the new holder
        self.assertEqual(sleeps, [2.0])

    def test_waiting_gives_up_after_the_time_and_says_so(self):
        now = [0.0]

        def sleep(seconds):
            now[0] += seconds

        with lock.exclusive(self.path, "exclude add"):
            with self.assertRaises(errors.PreconditionError) as cm:
                with lock.exclusive(self.path, "snapshot", wait=10, _sleep=sleep, _clock=lambda: now[0]):
                    pass
        self.assertIn("did not finish within 10 s", str(cm.exception))
        self.assertIn("exclude add", str(cm.exception))
        self.assertGreaterEqual(now[0], 10)

    def test_the_wait_is_never_longer_than_what_is_left(self):
        seen = []
        now = [0.0]

        def sleep(seconds):
            seen.append(seconds)
            now[0] += seconds

        with lock.exclusive(self.path, "x"):
            with self.assertRaises(errors.PreconditionError):
                with lock.exclusive(self.path, "y", wait=3, _sleep=sleep, _clock=lambda: now[0]):
                    pass
        self.assertEqual(seen, [2.0, 1.0])

    def test_run_command_passes_the_wait_of_the_profile(self):
        seen = {}

        @contextlib.contextmanager
        def fake(path, what, wait=0.0):
            seen["what"], seen["wait"] = what, wait
            yield

        with mock.patch.object(cli.lockmod, "exclusive", fake), \
                mock.patch.object(cli, "require_preflight", lambda ctx, skip=(): None), \
                mock.patch.object(cli, "cmd_snapshot", lambda ctx, args: 0), \
                mock.patch.object(cli, "cmd_capture", lambda ctx, args: 0), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["snapshot"]), 0)
            self.assertEqual(seen, {"what": "snapshot", "wait": 600})
            self.assertEqual(cli.main(["capture"]), 0)
            self.assertEqual(seen, {"what": "capture", "wait": 0})  # the others still refuse at once


if __name__ == "__main__":
    unittest.main()
