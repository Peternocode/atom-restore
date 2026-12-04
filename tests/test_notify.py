import os
import unittest

import helpers
from helpers import FakeRunner
from smartsnap import cli, config, errors, notify


class NotifyUserTests(helpers.Machine):
    def deliver(self, runner, session=True, user="pedro"):
        if session:
            self.put("run/user/1000/bus")
        return notify.notify_user(self.ctx(runner), user, "Title", "Body", "critical")

    def test_delivered_through_the_session_bus_of_the_user(self):
        runner = FakeRunner([(["runuser"], 0, "", "")])
        self.assertTrue(self.deliver(runner))
        cmd, mutating = runner.calls[0]
        self.assertFalse(mutating)
        self.assertEqual(cmd, ["runuser", "-u", "pedro", "--", "env", "DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus",
                               "notify-send", "--app-name=atom-restore", "--urgency=critical", "--", "Title", "Body"])

    def test_text_that_looks_like_an_option_stays_text(self):
        runner = FakeRunner([(["runuser"], 0, "", "")])
        self.put("run/user/1000/bus")
        notify.notify_user(self.ctx(runner), "pedro", "--help", "-u critical")
        cmd = runner.calls[0][0]
        self.assertEqual(cmd[cmd.index("--", 5):], ["--", "--help", "-u critical"])  # after the separator: not options

    def test_no_session_means_no_notification_and_no_command(self):
        runner = FakeRunner([])
        self.assertFalse(self.deliver(runner, session=False))
        self.assertEqual(runner.calls, [])

    def test_unknown_user(self):
        runner = FakeRunner([])
        with self.assertLogs("atom-restore", "WARNING") as logs:
            self.assertFalse(self.deliver(runner, user="nobody-here"))
        self.assertIn("cannot notify", logs.output[0])
        self.assertEqual(runner.calls, [])

    def test_a_refusal_is_not_an_error(self):
        with self.assertLogs("atom-restore", "WARNING") as logs:
            self.assertFalse(self.deliver(FakeRunner([(["runuser"], 1, "", "no such interface")])))
        self.assertIn("no such interface", logs.output[0])

    def test_a_missing_tool_is_not_an_error(self):
        with self.assertLogs("atom-restore", "WARNING") as logs:
            self.assertFalse(self.deliver(FakeRunner([], missing=["runuser"])))
        self.assertIn("command not found: runuser", logs.output[0])


class NotifyCommandTests(helpers.Machine):
    JOURNAL = (["journalctl"], 0, "line 1\nline 2\nbtrbk failed (exit 2)\n", "")
    INVOCATION = (["systemctl", "show", "-p", "InvocationID"], 0, "32f20abfeab9499c8aa5441e81748c28\n", "")

    def run_cmd(self, runner, cfg=None, config_path="/nonexistent/config.json", argv=("notify", "--unit", "atom-restore-send.service")):
        args = cli.build_parser().parse_args(list(argv))
        result = helpers.call(notify.cmd_notify, self.ctx(runner, cfg, config_path=config_path), args)
        return result.code, result.out

    def test_the_notification_carries_the_last_log_lines(self):
        self.put("run/user/1000/bus")
        runner = FakeRunner([self.INVOCATION, self.JOURNAL, (["runuser"], 0, "", "")])
        code, out = self.run_cmd(runner, config.Config(user="pedro"))
        self.assertEqual(code, 0)
        self.assertIn("atom-restore: the backup failed", out)
        sent = [c for c, _ in runner.calls if c[0] == "runuser"][0]
        self.assertEqual(sent[-2], "atom-restore: the backup failed")
        self.assertEqual(sent[-1], "line 1\nline 2\nbtrbk failed (exit 2)\nDetails: journalctl -u atom-restore-send.service")
        self.assertIn("--urgency=critical", sent)

    def test_only_the_last_lines_and_a_bounded_length(self):
        journal = (["journalctl"], 0, "\n".join("line %d %s" % (i, "x" * 200) for i in range(12)), "")
        self.put("run/user/1000/bus")
        runner = FakeRunner([self.INVOCATION, journal, (["runuser"], 0, "", "")])
        self.run_cmd(runner, config.Config(user="pedro"))
        body = [c for c, _ in runner.calls if c[0] == "runuser"][0][-1]
        self.assertLessEqual(len(body), notify.BODY_CHARS)
        self.assertIn("line 11", body)
        self.assertNotIn("line 0 ", body)

    def test_journalctl_asked_for_the_programs_lines_of_the_failed_run(self):
        runner = FakeRunner([self.INVOCATION, self.JOURNAL])
        self.run_cmd(runner, config.Config(user="pedro"))
        self.assertEqual(runner.calls[1][0], ["journalctl", "_SYSTEMD_INVOCATION_ID=32f20abfeab9499c8aa5441e81748c28",
                                               "-t", "atom-restore", "--no-pager", "-o", "cat"])

    def test_without_an_invocation_the_programs_last_lines_of_the_unit(self):
        runner = FakeRunner([(["systemctl", "show"], 0, "\n", ""), self.JOURNAL])
        self.run_cmd(runner, config.Config(user="pedro"))
        self.assertEqual(runner.calls[1][0], ["journalctl", "-u", "atom-restore-send.service", "-n", "12",
                                               "-t", "atom-restore", "--no-pager", "-o", "cat"])

    def test_the_title_says_what_failed_in_words_and_names_another_unit(self):
        for unit, title in (("atom-restore-check.service", "atom-restore: the backups need attention"),
                            ("other.service", "atom-restore: other.service failed")):
            _, out = self.run_cmd(FakeRunner([self.INVOCATION, self.JOURNAL]), config.Config(), argv=("notify", "--unit", unit))
            self.assertEqual(out.splitlines()[0], title)

    def test_no_log_lines(self):
        runner = FakeRunner([self.INVOCATION, (["journalctl"], 1, "", "no journal")])
        code, out = self.run_cmd(runner, config.Config())
        self.assertEqual(code, 0)
        self.assertIn("no log lines found; see: journalctl -u atom-restore-send.service", out)

    def test_it_always_succeeds_even_when_nobody_can_be_told(self):
        runner = FakeRunner([self.INVOCATION, self.JOURNAL])
        for cfg in (config.Config(), None):  # no user configured; configuration unreadable
            code, out = self.run_cmd(runner, cfg)
            self.assertEqual(code, 0)
            self.assertIn("failed", out)  # the message is in the journal at least

    def test_an_invalid_configuration_does_not_stop_it(self):
        bad = os.path.join(self.root, "bad.json")
        with open(bad, "w") as fh:
            fh.write("this is = = not json\n")
        with self.assertLogs("atom-restore", "WARNING") as logs:
            code, out = self.run_cmd(FakeRunner([self.INVOCATION, self.JOURNAL]), None, config_path=bad)
        self.assertEqual(code, 0)
        self.assertIn("failed", out)
        self.assertIn("no desktop notification", logs.output[0])

    def test_the_config_is_read_when_the_context_has_none(self):
        self.put("run/user/1000/bus")
        path = os.path.join(self.root, "config.json")
        with open(path, "w") as fh:
            fh.write(helpers.config_json(user="pedro"))
        runner = FakeRunner([self.INVOCATION, self.JOURNAL, (["runuser"], 0, "", "")])
        self.run_cmd(runner, None, config_path=path)
        self.assertTrue([c for c, _ in runner.calls if c[0] == "runuser"])

    def test_a_unit_name_with_odd_characters_is_refused(self):
        for bad in ("a b", "x;y", "$(id)", "../x", "a\nb", ""):
            code, _ = self.run_cmd(FakeRunner([self.INVOCATION, self.JOURNAL]), config.Config(), argv=("notify", "--unit", bad))
            self.assertIsInstance(code, errors.Failure, repr(bad))

    def test_profile_and_visibility(self):
        args = cli.build_parser().parse_args(["notify", "--unit", "x.service"])
        self.assertIs(args.profile, cli.NOTIFY)
        self.assertEqual(cli.NOTIFY, {"preflight": False, "config": False, "lock": False})
        self.assertNotIn("notify", cli.build_parser().format_help())  # a hidden command

    def test_the_generated_unit_calls_it_the_way_it_is_defined(self):
        from smartsnap import render
        exec_start = render.render_units(config.Config())["atom-restore-notify@.service"].split("ExecStart=")[1].split("\n")[0]
        self.assertEqual(exec_start, render.INSTALL_BIN + " notify --unit %i")


if __name__ == "__main__":
    unittest.main()
