import argparse
import contextlib
import io
import os
import re
import signal
import tempfile
import threading
import unittest
from unittest import mock

import helpers
from helpers import FakeRunner, TestCase, World, capture_rules, recorded_ctx
from smartsnap import capture, cli, errors, lock


class _LockFile:
    """A lock file of its own for every test, instead of /run/lock (root only)."""

    def __enter__(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self._tmp.name, "atom-restore.lock")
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


class CliTests(TestCase):
    def test_every_command_of_the_contract_parses(self):
        for argv in (
            ["install"], ["disk", "enroll", "/dev/sdb"], ["disk", "adopt", "/dev/sdb"], ["disk", "list"],
            ["exclude", "add", "/p", "--nocow"], ["exclude", "list"], ["capture"], ["send", "--if-connected"],
            ["savepoint", "create", "why"], ["savepoint", "list"], ["savepoint", "remove", "20261120T1200"],
            ["check"], ["status", "--json"], ["list", "--backup-root", "/m", "--json"],
            ["restore", "path", "/p", "--date", "2026-11-01", "--from", "target", "--to", "/d", "--backup-root", "/m"],
            ["restore", "system", "--backup-root", "/m", "--date", "D", "--dry-run"],
        ):
            args = cli.build_parser().parse_args(argv)
            self.assertTrue(callable(args.handler), argv)

    def test_preflight_failure_exit_3(self):
        code, _, err = run_main(["send"], preflight=refuse)
        self.assertEqual(code, 3)
        self.assertIn("nope", err)

    def test_portable_commands_skip_preflight_and_do_not_read_the_config(self):
        def no_config(path):
            raise AssertionError("config read by a portable command")
        seen = []

        def handler(ctx, args):
            seen.append(ctx.cfg)
            return 0
        with mock.patch.object(cli, "load_config", no_config), mock.patch.object(cli, "cmd_list", handler), \
                mock.patch.object(cli, "cmd_restore_path", handler):
            for argv in (["list"], ["restore", "path", "/x", "--backup-root", "/m"]):
                code, _, _ = run_main(["--config", "/nonexistent/bad.json"] + argv, preflight=refuse)
                self.assertEqual(code, 0, argv)  # the preflight that would have refused did not run
        self.assertEqual(seen, [None, None])

    def test_every_command_has_a_known_profile(self):
        profiles = (cli.READS, cli.CHANGES, cli.PORTABLE, cli.VIEWS, cli.INSTALL, cli.RESTORE, cli.HELP)
        for argv in (["install"], ["disk", "list"], ["exclude", "add", "/p"], ["capture"], ["list"], ["help"],
                     ["restore", "path", "/p"], ["restore", "system", "--backup-root", "/m"]):
            self.assertTrue(any(cli.build_parser().parse_args(argv).profile is p for p in profiles), argv)

    def test_savepoint_list_needs_no_root(self):
        # 5.9: it reads files anyone may read, like `list`; seen on the host, where it asked for sudo
        with mock.patch.object(cli, "cmd_savepoint_list", lambda ctx, args: 0):
            self.assertEqual(run_main(["savepoint", "list"], preflight=refuse)[0], 0)

    def test_a_resolver_answers_before_the_preflight(self):
        # E.4: `savepoint remove` without a name is answered without root, with the savepoints to choose from
        def resolve(ctx, args):
            raise errors.UsageError("name the savepoint to remove")
        with mock.patch.object(cli, "resolve_remove", resolve):
            code, _, err = run_main(["savepoint", "remove"], preflight=refuse)
        self.assertEqual(code, 2)
        self.assertIn("name the savepoint to remove", err)

    def test_verbose_and_dry_run_after_a_group(self):
        args = cli.build_parser().parse_args(["disk", "-v", "list", "--dry-run"])
        self.assertTrue(args.verbose and args.dry_run)


class LockTests(TestCase):
    def test_a_second_changing_command_is_refused_and_names_the_first(self):
        with _LockFile() as path:
            with lock.exclusive(path, "exclude add"):
                code, _, err = run_main(["disk", "adopt", "/dev/x"], preflight=ok, lock_path=path)
        self.assertEqual(code, 3)
        self.assertIn("another atom-restore command is running", err)
        self.assertIn("exclude add", err)

    def test_reading_commands_and_dry_runs_do_not_wait_for_it(self):
        with _LockFile() as path:
            with lock.exclusive(path, "send"):
                for argv in (["--dry-run", "disk", "adopt", "/dev/x"],):
                    code, _, err = run_main(argv, preflight=ok, lock_path=path)
                    self.assertNotIn("another atom-restore command is running", err, argv)
                    self.assertIn("/dev/x is not a block device", err, argv)  # it got past the lock

    def test_released_after_the_command(self):
        with _LockFile() as path:
            run_main(["disk", "adopt", "/dev/x"], preflight=ok, lock_path=path)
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


class ErrorBoundaryTests(TestCase):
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
            p = os.path.join(d, "c.json")
            with open(p, "w") as fh:
                fh.write(helpers.config_json(pool=5))
            code, _, err = run_main(["--config", p, "disk", "adopt", "/dev/x"], preflight=ok)
        self.assertEqual(code, 1)
        self.assertIn("pool must be str", err)

class SignalTests(TestCase):
    """ADR-0127: a hangup or a terminate ends the command as an exit, after the cleanup of what it opened."""

    def sent(self, number):
        ran = []

        def handler(ctx, args):
            try:
                os.kill(os.getpid(), number)  # delivered to this thread before the next line
                ran.append("not reached")
            finally:
                ran.append("closed")  # what `with restore_disk.opened(...)` does
        with mock.patch.object(cli, "cmd_capture", handler):
            code, _, _ = run_main(["capture"], preflight=ok)  # run_main takes a SystemExit for its code
        return code, ran

    def test_a_hangup_and_a_terminate_run_the_cleanup_and_exit_with_the_status_of_a_shell(self):
        for number, status in ((signal.SIGHUP, 129), (signal.SIGTERM, 143)):
            with self.subTest(signal=number.name):
                self.assertEqual(self.sent(number), (status, ["closed"]))

    def test_the_handlers_of_the_caller_are_back_afterwards(self):
        before = (signal.getsignal(signal.SIGHUP), signal.getsignal(signal.SIGTERM))
        self.sent(signal.SIGTERM)
        self.assertEqual((signal.getsignal(signal.SIGHUP), signal.getsignal(signal.SIGTERM)), before)

    def test_off_the_main_thread_nothing_is_changed(self):
        before = signal.getsignal(signal.SIGTERM)
        seen = []

        def inside():
            with cli.ended_by_signals():
                seen.append(signal.getsignal(signal.SIGTERM))
        thread = threading.Thread(target=inside)
        thread.start()
        thread.join()
        self.assertEqual(seen, [before])



def visible_parsers(parser=None, prefix=()):
    """(command words, parser, its one-line help) of every command and group that --help shows, depth first."""
    parser = parser or cli.build_parser()
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            shown = {a.dest: a.help for a in action._choices_actions}
            for name, sub in action.choices.items():
                if name in shown:
                    yield prefix + (name,), sub, shown[name]
                    yield from visible_parsers(sub, prefix + (name,))


# What help text never says (section 8): a section of the spec, which the person does not have ("(7.6)", "(E.21)",
# "(A6, B9)"), and a period that the configuration can change.
NOT_IN_HELP = re.compile(r"\((?:\d+\.\d+|E\.\d+|[A-C]\d)|\b(?:daily|hourly|weekly|every (?:day|hour|week))\b", re.I)


class HelpTests(TestCase):
    def test_help_of_a_command_is_its_dash_dash_help(self):
        for words, _, _ in visible_parsers():
            self.assertEqual(run_main(["help"] + list(words)), run_main(list(words) + ["--help"]), words)
        self.assertEqual(run_main(["help"]), run_main(["--help"]))
        self.assertEqual(run_main(["-h"]), run_main(["--help"]))

    def test_no_command_prints_the_overview_as_a_usage_error(self):
        code, out, err = run_main([])
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(err, run_main(["help"])[1])

    def test_help_of_an_unknown_command_is_a_usage_error(self):
        code, out, err = run_main(["help", "nosuch"])
        self.assertEqual((code, out), (2, ""))
        self.assertIn("invalid choice: 'nosuch'", err)

    def test_the_overview_lists_every_command_once_by_task(self):
        """Each command, or each subcommand of a group, is under one section; `capture`, which `send` runs, and
        `help`, named at the end, are not listed."""
        _, out, _ = run_main(["help"])
        listed = {}
        section = None
        for line in out.splitlines():
            if line[:1].isalpha() and line.endswith(":"):
                section = line[:-1]
            elif section in cli.SECTIONS and line.strip():
                name = " ".join(line.split()[:2]) if line.split()[0] == "restore" else line.split()[0]
                self.assertNotIn(name, listed, name)
                listed[name] = section
        self.assertEqual([s for s in cli.SECTIONS if s in listed.values()], list(cli.SECTIONS))
        for words, _, _ in visible_parsers():
            top = " ".join(words[:1])
            whole = " ".join(words)
            if words[0] in ("capture", "help"):
                self.assertNotIn(top, listed)
            elif len(words) == 1 or words[0] == "restore":
                self.assertTrue(whole in listed or any(n.startswith(whole + " ") for n in listed), whole)
        self.assertIn("atom-restore help COMMAND", out)

    def test_every_command_and_option_is_explained(self):
        for words, parser, line in visible_parsers():
            self.assertTrue(line, words)
            self.assertTrue(parser.description, words)
            for action in parser._actions:
                if action.help != argparse.SUPPRESS and not isinstance(action, argparse._SubParsersAction):
                    self.assertTrue(action.help, (words, action.dest))

    def test_help_names_no_spec_section_and_no_configurable_period(self):
        texts = [("overview", run_main(["help"])[1])]
        texts += [(" ".join(w), run_main(list(w) + ["--help"])[1]) for w, _, _ in visible_parsers()]
        for name, text in texts:
            self.assertIsNone(NOT_IN_HELP.search(text), (name, NOT_IN_HELP.search(text)))

    def test_the_check_on_help_text_finds_what_it_is_for(self):
        for bad in ("keep this /etc file (7.6)", "opens it (E.21)", "where it needs it (A6, B9)", "the daily timer"):
            self.assertIsNotNone(NOT_IN_HELP.search(bad), bad)
        self.assertIsNone(NOT_IN_HELP.search("--date 2026-11-14 (the end of that day), /dev/sdb"))


class MessageTests(TestCase):
    ROOTLESS = ("list", "restore path", "savepoint list", "help")  # section 8: these run without root
    TOLD = re.compile(r"(?i)\b(?:run|with|consider)\s+`atom-restore ([a-z]+(?: [a-z]+)?)")

    def told_to_run(self):
        """(file, line, command) of every message in the code that tells the person to run a atom-restore command."""
        src = os.path.join(helpers.ROOT, "src", "smartsnap")
        for name in sorted(os.listdir(src)):
            if name.endswith(".py"):
                with open(os.path.join(src, name), encoding="utf-8") as fh:
                    for n, line in enumerate(fh, 1):
                        for m in self.TOLD.finditer(line):
                            yield name, n, m.group(1)

    def test_a_command_the_person_is_told_to_run_has_sudo_where_it_needs_root(self):
        for name, n, words in self.told_to_run():
            self.assertTrue(any(words == r or words.startswith(r + " ") for r in self.ROOTLESS),
                            "%s:%d tells the person to run `atom-restore %s` without sudo" % (name, n, words))

    def test_the_check_finds_what_it_is_for(self):
        self.assertEqual(self.TOLD.findall("run `atom-restore send` to remove it"), ["send"])
        self.assertEqual(self.TOLD.findall("run `sudo atom-restore send`"), [])


class UsageTests(TestCase):
    def test_usage_errors_exit_2(self):
        for argv in ([], ["bogus"], ["restore"], ["restore", "system"], ["disk"], ["exclude", "add"]):
            code, _, _ = run_main(argv, preflight=ok)
            self.assertEqual(code, 2, argv)

    def test_a_group_without_an_action_prints_its_help_as_a_usage_error(self):
        for group in ("disk", "exclude", "savepoint", "restore"):
            code, out, err = run_main([group])
            self.assertEqual((code, out), (2, ""), group)
            self.assertEqual(err, run_main(["help", group])[1], group)
            self.assertIn("Run 'atom-restore help %s " % group, err)

    def test_help_in_the_place_of_an_action_names_the_help_that_exists(self):
        code, out, err = run_main(["savepoint", "help"])
        self.assertEqual((code, out), (2, ""))
        self.assertIn("run 'atom-restore help savepoint'", err)
        self.assertNotIn("choose from", err)

    def test_left_over_words_are_reported_with_the_usage_of_their_command(self):
        code, _, err = run_main(["send", "now"])
        self.assertEqual(code, 2)
        self.assertTrue(err.startswith("usage: atom-restore send "), err)
        self.assertIn("atom-restore send: error: unrecognized arguments: now", err)

    def test_version(self):
        code, out, _ = run_main(["--version"])
        self.assertEqual(code, 0)
        self.assertIn("atom-restore", out)

    def test_exit_code_mapping(self):
        self.assertEqual(
            [c.exit_code for c in (errors.Failure, errors.UsageError, errors.PreconditionError, errors.Declined,
                                   errors.VerificationError)],
            [1, 2, 3, 4, 5])



class DryRunTests(World):
    def test_capture_dry_run_writes_nothing(self):
        ctx = recorded_ctx(self, FakeRunner(capture_rules(), dry_run=True))
        target = self.path("/out/x/capture")
        args = cli.build_parser().parse_args(["--dry-run", "capture", "--bundle-dir", target])
        result = helpers.call(capture.cmd_capture, ctx, args)
        self.assertEqual(result.code, 0)
        self.assertIn("would write", result.out)
        self.assertIn("product_uuid", result.err)  # the recorded machine was read as a normal user
        self.assertFalse(os.path.exists(os.path.dirname(target)))


if __name__ == "__main__":
    unittest.main()
