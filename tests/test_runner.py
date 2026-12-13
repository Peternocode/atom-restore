import os
import tempfile
import unittest
from unittest import mock

import helpers
from smartsnap import errors, runner


class RunnerTests(helpers.TestCase):
    def test_success_text(self):
        r = runner.Runner().run(["echo", "hi"])
        self.assertEqual((r.returncode, r.stdout), (0, "hi\n"))

    def test_binary(self):
        r = runner.Runner().run(["printf", "a\\000b"], text=False)
        self.assertEqual(r.stdout, b"a\x00b")

    def test_failure_raises_with_stderr(self):
        with self.assertRaises(errors.Failure) as cm:
            runner.Runner().run(["sh", "-c", "echo boom >&2; exit 3"])
        self.assertIn("boom", str(cm.exception))
        self.assertIn("exit 3", str(cm.exception))

    def test_check_false_returns_code(self):
        self.assertEqual(runner.Runner().run(["false"], check=False).returncode, 1)

    def test_missing_command(self):
        with self.assertRaises(errors.Failure) as cm:
            runner.Runner().run(["definitely-not-a-command-xyz"])
        self.assertIn("not found", str(cm.exception))

    def test_a_script_whose_interpreter_is_missing_is_named_with_its_interpreter(self):
        # the kernel says ENOENT for both; bash says "bad interpreter" (E.5, ADR-0091: btrbk without Perl)
        with tempfile.TemporaryDirectory() as d:
            script = os.path.join(d, "btrbk")
            with open(script, "w") as fh:
                fh.write("#!/nonexistent/perl\nprint 1;\n")
            os.chmod(script, 0o755)
            with self.assertRaises(errors.Failure) as cm:
                runner.Runner().run([script, "--version"])
        self.assertEqual(str(cm.exception), "%s cannot run: its interpreter /nonexistent/perl is not on this system "
                                            "(the first line of %s)" % (script, script))

    def test_shell_string_rejected(self):
        with self.assertRaises(TypeError):
            runner.Runner().run("echo hi")

    def test_no_shell_interpretation(self):
        r = runner.Runner().run(["echo", "$HOME; rm -rf /"])
        self.assertEqual(r.stdout, "$HOME; rm -rf /\n")

    def test_dry_run_skips_mutating_only(self):
        with tempfile.TemporaryDirectory() as d:
            target = os.path.join(d, "created")
            r = runner.Runner(dry_run=True)
            r.run(["touch", target], mutating=True)
            self.assertFalse(os.path.exists(target))
            self.assertEqual(r.run(["echo", "x"]).stdout, "x\n")  # read-only still runs
            runner.Runner(dry_run=False).run(["touch", target], mutating=True)
            self.assertTrue(os.path.exists(target))

    def test_locale_is_fixed(self):
        self.assertEqual(runner.Runner().run(["sh", "-c", "echo $LC_ALL"]).stdout, "C\n")

    def test_input_reaches_the_command_on_stdin(self):
        # the way a passphrase travels (E.14): on stdin, never in the command line
        self.assertEqual(runner.Runner().run(["cat"], input="secret\n").stdout, "secret\n")
        self.assertEqual(runner.Runner().run(["cat"], input=b"\x00\xff", text=False).stdout, b"\x00\xff")

    def test_a_timeout_is_a_failure(self):
        with self.assertRaises(errors.Failure) as cm:
            runner.Runner().run(["sleep", "5"], timeout=0.05)
        self.assertIn("timed out", str(cm.exception))

    def test_the_error_of_a_binary_command_shows_the_end_of_its_stderr(self):
        with self.assertRaises(errors.Failure) as cm:
            runner.Runner().run(["sh", "-c", "echo boom >&2; exit 1"], text=False)
        self.assertIn("boom", str(cm.exception))

    def test_a_full_disk_is_said_so_with_what_to_do(self):
        # ADR-0129 item 4: the text of ENOSPC in the stderr of a command, in both ways a command is run
        say = "echo 'write error: No space left on device' >&2; exit 1"
        for run in (lambda: runner.Runner().run(["sh", "-c", say]),
                    lambda: runner.Runner().pipe(["sh", "-c", say], ["cat"]),
                    lambda: runner.Runner().run(["sh", "-c", say], text=False)):
            with self.assertRaises(errors.Failure) as cm:
                run()
            self.assertIn("No space left on device", str(cm.exception))
            self.assertIn(runner.FULL_DISK_HINT, str(cm.exception))

    def test_the_note_names_the_place_and_what_is_free_there(self):
        note = runner.full_disk_note("x: No space left on device", "/")
        self.assertRegex(note, r"\nran out of space on / \(.+ free now\)\n")
        self.assertIn(runner.FULL_DISK_HINT, note)
        self.assertEqual(runner.full_disk_note("x: network unreachable", "/"), "")

    def test_the_words_of_flatpak_and_ostree_for_a_full_disk_are_known(self):
        for said in ("error: Not enough disk space to complete this operation",
                     "error: min-free-space-percent '3%' would be exceeded"):
            self.assertIn(runner.FULL_DISK_HINT, runner.full_disk_note(said), said)

    def test_another_failure_gets_no_hint_of_space(self):
        with self.assertRaises(errors.Failure) as cm:
            runner.Runner().run(["sh", "-c", "echo boom >&2; exit 3"])
        self.assertNotIn("lack of space", str(cm.exception))

    def test_stdin_is_not_inherited(self):
        self.assertEqual(runner.Runner().run(["cat"]).stdout, "")

    def test_a_long_step_named_by_what_is_shown_while_it_runs(self):
        """ADR-0115: `what=` wraps the command in an activity; without it nothing is shown."""
        shown = []

        class Recorder:
            def __init__(self, what):
                shown.append(what)

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return None

        with mock.patch.object(runner, "activity", Recorder):
            runner.Runner().run(["true"], what="copying x")
            runner.Runner().run(["true"])
            runner.Runner(dry_run=True).run(["true"], mutating=True, what="not run")
        self.assertEqual(shown, ["copying x"])

if __name__ == "__main__":
    unittest.main()
