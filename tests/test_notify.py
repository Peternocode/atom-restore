import os
import unittest

import helpers
from helpers import FakeRunner
from smartsnap import cli, config, errors, notify


class World(helpers.World):
    def setUp(self):
        super().setUp()
        self.put("/etc/passwd", helpers.PASSWD)
        self.state_path = self.path("/var/lib/smartsnap/state.json")
        self.mkdir(helpers.POOL)

    def ctx(self, runner, cfg=None, **kw):
        return self.make_ctx(runner, cfg, **kw)


class NotifyUserTests(World):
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
                               "notify-send", "--app-name=smartsnap", "--urgency=critical", "--", "Title", "Body"])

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
        with self.assertLogs("smartsnap", "WARNING") as logs:
            self.assertFalse(self.deliver(runner, user="nobody-here"))
        self.assertIn("cannot notify", logs.output[0])
        self.assertEqual(runner.calls, [])

    def test_a_refusal_is_not_an_error(self):
        with self.assertLogs("smartsnap", "WARNING") as logs:
            self.assertFalse(self.deliver(FakeRunner([(["runuser"], 1, "", "no such interface")])))
        self.assertIn("no such interface", logs.output[0])

    def test_a_missing_tool_is_not_an_error(self):
        with self.assertLogs("smartsnap", "WARNING") as logs:
            self.assertFalse(self.deliver(FakeRunner([], missing=["runuser"])))
        self.assertIn("command not found: runuser", logs.output[0])


class NotifyCommandTests(World):
    JOURNAL = (["journalctl", "-u"], 0, "line 1\nline 2\nbtrbk failed (exit 2)\n", "")

    def run_cmd(self, runner, cfg=None, config_path="/nonexistent/config.toml", argv=("notify", "--unit", "smartsnap-snapshot.service")):
        args = cli.build_parser().parse_args(list(argv))
        result = helpers.call(notify.cmd_notify, self.ctx(runner, cfg, config_path=config_path), args)
        return result.code, result.out

    def test_the_notification_carries_the_last_log_lines(self):
        self.put("run/user/1000/bus")
        runner = FakeRunner([self.JOURNAL, (["runuser"], 0, "", "")])
        code, out = self.run_cmd(runner, config.Config(user="pedro"))
        self.assertEqual(code, 0)
        self.assertIn("smartsnap: smartsnap-snapshot.service failed", out)
        sent = [c for c, _ in runner.calls if c[0] == "runuser"][0]
        self.assertEqual(sent[-2], "smartsnap: smartsnap-snapshot.service failed")
        self.assertIn("btrbk failed (exit 2)", sent[-1])
        self.assertIn("--urgency=critical", sent)

    def test_only_the_last_lines_and_a_bounded_length(self):
        journal = (["journalctl", "-u"], 0, "\n".join("line %d %s" % (i, "x" * 200) for i in range(12)), "")
        self.put("run/user/1000/bus")
        runner = FakeRunner([journal, (["runuser"], 0, "", "")])
        self.run_cmd(runner, config.Config(user="pedro"))
        body = [c for c, _ in runner.calls if c[0] == "runuser"][0][-1]
        self.assertLessEqual(len(body), notify.BODY_CHARS)
        self.assertIn("line 11", body)
        self.assertNotIn("line 0 ", body)

    def test_journalctl_asked_for_exactly_this_unit(self):
        runner = FakeRunner([self.JOURNAL])
        self.run_cmd(runner, config.Config(user="pedro"))
        self.assertEqual(runner.calls[0][0], ["journalctl", "-u", "smartsnap-snapshot.service", "-n", "12",
                                               "--no-pager", "-o", "cat"])

    def test_no_log_lines(self):
        runner = FakeRunner([(["journalctl", "-u"], 1, "", "no journal")])
        code, out = self.run_cmd(runner, config.Config())
        self.assertEqual(code, 0)
        self.assertIn("no log lines found; see: journalctl -u smartsnap-snapshot.service", out)

    def test_it_always_succeeds_even_when_nobody_can_be_told(self):
        runner = FakeRunner([self.JOURNAL])
        for cfg in (config.Config(), None):  # no user configured; configuration unreadable
            code, out = self.run_cmd(runner, cfg)
            self.assertEqual(code, 0)
            self.assertIn("failed", out)  # the message is in the journal at least

    def test_an_invalid_configuration_does_not_stop_it(self):
        bad = os.path.join(self.root, "bad.toml")
        with open(bad, "w") as fh:
            fh.write("this is = = not toml\n")
        with self.assertLogs("smartsnap", "WARNING") as logs:
            code, out = self.run_cmd(FakeRunner([self.JOURNAL]), None, config_path=bad)
        self.assertEqual(code, 0)
        self.assertIn("failed", out)
        self.assertIn("no desktop notification", logs.output[0])

    def test_the_config_is_read_when_the_context_has_none(self):
        self.put("run/user/1000/bus")
        path = os.path.join(self.root, "config.toml")
        with open(path, "w") as fh:
            fh.write('user = "pedro"\n')
        runner = FakeRunner([self.JOURNAL, (["runuser"], 0, "", "")])
        self.run_cmd(runner, None, config_path=path)
        self.assertTrue([c for c, _ in runner.calls if c[0] == "runuser"])

    def test_a_unit_name_with_odd_characters_is_refused(self):
        for bad in ("a b", "x;y", "$(id)", "../x", "a\nb", ""):
            code, _ = self.run_cmd(FakeRunner([self.JOURNAL]), config.Config(), argv=("notify", "--unit", bad))
            self.assertIsInstance(code, errors.Failure, repr(bad))

    def test_profile_and_visibility(self):
        args = cli.build_parser().parse_args(["notify", "--unit", "x.service"])
        self.assertIs(args.profile, cli.NOTIFY)
        self.assertEqual(cli.NOTIFY, {"preflight": False, "config": False, "lock": False})
        self.assertNotIn("notify", cli.build_parser().format_help())  # a hidden command

    def test_the_generated_unit_calls_it_the_way_it_is_defined(self):
        from smartsnap import render
        exec_start = render.render_units()["smartsnap-notify@.service"].split("ExecStart=")[1].split("\n")[0]
        self.assertEqual(exec_start, render.INSTALL_BIN + " notify --unit %i")


if __name__ == "__main__":
    unittest.main()
