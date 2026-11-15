import contextlib
import io
import os
import tempfile
import unittest
from unittest import mock

import helpers  # noqa: F401 (puts src/ on sys.path)
from smartsnap import capture, cli, errors, lock


class _LockFile:
    """A lock file of its own for every test, instead of /run/lock (root only)."""

    def __enter__(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self._tmp.name, "smartsnap.lock")
        self._patch = mock.patch.object(lock, "LOCK_PATH", self.path)
        self._patch.start()
        return self.path

    def __exit__(self, *exc):
        self._patch.stop()
        self._tmp.cleanup()


def run_main(argv, preflight=None, lock_path=None):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.ExitStack() as stack:
        stack.enter_context(contextlib.redirect_stdout(out))
        stack.enter_context(contextlib.redirect_stderr(err))
        if lock_path is None:
            stack.enter_context(_LockFile())
        else:
            stack.enter_context(mock.patch.object(lock, "LOCK_PATH", lock_path))
        if preflight is not None:
            stack.enter_context(mock.patch.object(cli, "require_preflight", preflight))
        try:
            code = cli.main(argv)
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


def ok(ctx, skip=()):
    return None


def refuse(ctx, skip=()):
    raise errors.PreconditionError("nope")


class CliTests(unittest.TestCase):
    def test_every_command_of_the_contract_parses(self):
        for argv in (
            ["install"], ["disk", "enroll", "/dev/sdb"], ["disk", "adopt", "/dev/sdb"], ["disk", "list"],
            ["exclude", "add", "/p", "--nocow"], ["exclude", "list"], ["capture"], ["snapshot"], ["send"],
            ["check"], ["status", "--json"], ["space"], ["list", "--backup-root", "/m", "--json"],
            ["restore", "path", "/p", "--date", "2026-11-01", "--from", "target", "--to", "/d", "--backup-root", "/m"],
            ["restore", "system", "--backup-root", "/m", "--date", "D", "--dry-run"],
        ):
            args = cli.build_parser().parse_args(argv)
            self.assertTrue(callable(args.handler), argv)

    def test_stubs_exit_3_after_preflight(self):
        for argv in (["send"], ["status"], ["disk", "adopt", "/dev/x"], ["restore", "system", "--backup-root", "/m"]):
            code, _, err = run_main(argv, preflight=ok)
            self.assertEqual(code, 3, argv)
            self.assertIn("not implemented", err)

    def test_preflight_failure_exit_3(self):
        code, _, err = run_main(["send"], preflight=refuse)
        self.assertEqual(code, 3)
        self.assertIn("nope", err)

    def test_portable_commands_skip_preflight(self):
        for argv in (["list"], ["restore", "path", "/x", "--backup-root", "/m"]):
            code, _, err = run_main(argv, preflight=refuse)
            self.assertEqual(code, 3, argv)
            self.assertIn("not implemented", err)  # reached the stub, not the preflight

    def test_portable_commands_do_not_read_the_config(self):
        def no_config(path):
            raise AssertionError("config read by a portable command")
        seen = []
        with mock.patch.object(cli, "load_config", no_config), \
                mock.patch.object(cli, "_stub", lambda m: lambda ctx, args: seen.append(ctx.cfg) or 3):
            for argv in (["list"], ["restore", "path", "/x", "--backup-root", "/m"]):
                code, _, _ = run_main(["--config", "/nonexistent/bad.toml"] + argv, preflight=refuse)
                self.assertEqual(code, 3, argv)
        self.assertEqual(seen, [None, None])

    def test_every_command_has_a_known_profile(self):
        profiles = (cli.READS, cli.CHANGES, cli.PORTABLE, cli.INSTALL)
        for argv in (["install"], ["disk", "list"], ["exclude", "add", "/p"], ["capture"], ["list"],
                     ["restore", "path", "/p"], ["restore", "system", "--backup-root", "/m"]):
            self.assertTrue(any(cli.build_parser().parse_args(argv).profile is p for p in profiles), argv)

    def test_verbose_and_dry_run_after_a_group(self):
        args = cli.build_parser().parse_args(["disk", "-v", "list", "--dry-run"])
        self.assertTrue(args.verbose and args.dry_run)


class LockTests(unittest.TestCase):
    def test_a_second_changing_command_is_refused_and_names_the_first(self):
        with _LockFile() as path:
            with lock.exclusive(path, "exclude add"):
                code, _, err = run_main(["send"], preflight=ok, lock_path=path)
        self.assertEqual(code, 3)
        self.assertIn("another smartsnap command is running", err)
        self.assertIn("exclude add", err)

    def test_reading_commands_and_dry_runs_do_not_wait_for_it(self):
        with _LockFile() as path:
            with lock.exclusive(path, "send"):
                for argv in (["status"], ["--dry-run", "send"]):
                    code, _, err = run_main(argv, preflight=ok, lock_path=path)
                    self.assertIn("not implemented", err, argv)

    def test_released_after_the_command(self):
        with _LockFile() as path:
            run_main(["send"], preflight=ok, lock_path=path)
            with lock.exclusive(path, "next"):
                pass

    def test_the_handler_runs_while_the_lock_is_held(self):
        held = []

        def handler(ctx, args):
            with self.assertRaises(errors.PreconditionError):
                with lock.exclusive(lock.LOCK_PATH, "other"):
                    pass
            held.append(True)
            return 0

        with mock.patch.object(cli, "cmd_capture", handler):
            code, _, _ = run_main(["capture"], preflight=ok)
        self.assertEqual((code, held), (0, [True]))


class ErrorBoundaryTests(unittest.TestCase):
    def test_an_unexpected_os_error_is_a_message_and_exit_1(self):
        def handler(ctx, args):
            raise PermissionError(13, "Permission denied", "/etc/x")
        with mock.patch.object(cli, "cmd_capture", handler):
            code, _, err = run_main(["capture"], preflight=ok)
        self.assertEqual(code, 1)
        self.assertIn("Permission denied: '/etc/x'", err)
        self.assertNotIn("Traceback", err)

    def test_an_invalid_config_is_exit_1_before_anything_runs(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "c.toml")
            with open(p, "w") as fh:
                fh.write("pool = 5\n")
            code, _, err = run_main(["--config", p, "send"], preflight=ok)
        self.assertEqual(code, 1)
        self.assertIn("pool must be str", err)


class UsageTests(unittest.TestCase):
    def test_usage_errors_exit_2(self):
        for argv in ([], ["bogus"], ["restore"], ["restore", "system"], ["disk"], ["exclude", "add"]):
            code, _, _ = run_main(argv, preflight=ok)
            self.assertEqual(code, 2, argv)

    def test_version(self):
        code, out, _ = run_main(["--version"])
        self.assertEqual(code, 0)
        self.assertIn("smartsnap", out)

    def test_exit_code_mapping(self):
        self.assertEqual(
            [c.exit_code for c in (errors.Failure, errors.PreconditionError, errors.Declined, errors.VerificationError)],
            [1, 3, 4, 5])

    def test_capture_dry_run_writes_nothing(self):
        import os
        import tempfile
        from test_capture import build_host, rules, make_ctx
        from helpers import FakeRunner
        with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as out:
            ctx = make_ctx(build_host(tmp), FakeRunner(rules(), dry_run=True))
            target = os.path.join(out, "x", "capture")
            ns = cli.build_parser().parse_args(["--dry-run", "capture", "--bundle-dir", target])
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                self.assertEqual(capture.cmd_capture(ctx, ns), 0)
            self.assertIn("would write", buf.getvalue())
            self.assertFalse(os.path.exists(os.path.dirname(target)))


if __name__ == "__main__":
    unittest.main()
