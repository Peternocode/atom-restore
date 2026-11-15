import contextlib
import io
import unittest
from unittest import mock

import helpers  # noqa: F401 (puts src/ on sys.path)
from smartsnap import capture, cli, errors


def run_main(argv, preflight=None):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            if preflight is None:
                code = cli.main(argv)
            else:
                with mock.patch.object(cli, "require_preflight", preflight):
                    code = cli.main(argv)
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


def ok(ctx):
    return None


def refuse(ctx):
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
        for argv in (["install"], ["send"], ["disk", "list"], ["restore", "system", "--backup-root", "/m"]):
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
