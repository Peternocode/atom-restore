import contextlib
import datetime
import io
import json
import os
import tempfile
import unittest
from unittest import mock

from helpers import FIXED_NOW, FakeRunner
from smartsnap import check, cli, config, context, errors, notify, state

LUKS = "b9b80d18-072c-45b0-b7c7-df942d5f3c1b"
DISK = config.Target(LUKS, "fb6940c7-716a-4e33-8975-a1384c9c7ae1", "disk-a")
HOUR = datetime.timedelta(hours=1)


def stamp(delta):
    return (FIXED_NOW - delta).strftime("%Y-%m-%dT%H:%M:%SZ")


class World(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = os.path.realpath(self._tmp.name)
        self.put("etc/passwd", "root:x:0:0:root:/root:/bin/bash\npedro:x:1000:1000::/home/pedro:/bin/bash\n")
        self.state_path = os.path.join(self.root, "var/lib/smartsnap/state.json")
        os.makedirs(os.path.join(self.root, "var/mnt/btr_pool"))

    def tearDown(self):
        self._tmp.cleanup()

    def put(self, rel, text=""):
        p = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as fh:
            fh.write(text)

    def ctx(self, runner, cfg=None, **kw):
        return context.Context(runner, context.Host(self.root), cfg, 0, {}, lambda: FIXED_NOW, "h", **kw)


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
        self.assertFalse(self.deliver(runner, user="nobody-here"))
        self.assertEqual(runner.calls, [])

    def test_a_refusal_is_not_an_error(self):
        self.assertFalse(self.deliver(FakeRunner([(["runuser"], 1, "", "no such interface")])))

    def test_a_missing_tool_is_not_an_error(self):
        class Missing(FakeRunner):
            def run(self, argv, **kw):
                raise errors.Failure("command not found: runuser")
        self.assertFalse(self.deliver(Missing([])))


class NotifyCommandTests(World):
    JOURNAL = (["journalctl", "-u"], 0, "line 1\nline 2\nbtrbk failed (exit 2)\n", "")

    def run_cmd(self, runner, cfg=None, config_path="/nonexistent/config.toml", argv=("notify", "--unit", "smartsnap-snapshot.service")):
        args = cli.build_parser().parse_args(list(argv))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = notify.cmd_notify(self.ctx(runner, cfg, config_path=config_path), args)
        return code, out.getvalue()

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
        code, out = self.run_cmd(FakeRunner([self.JOURNAL]), None, config_path=bad)
        self.assertEqual(code, 0)
        self.assertIn("failed", out)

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
            with self.assertRaises(errors.Failure, msg=repr(bad)):
                self.run_cmd(FakeRunner([self.JOURNAL]), config.Config(), argv=("notify", "--unit", bad))

    def test_profile_and_visibility(self):
        args = cli.build_parser().parse_args(["notify", "--unit", "x.service"])
        self.assertIs(args.profile, cli.NOTIFY)
        self.assertEqual(cli.NOTIFY, {"preflight": False, "config": False, "lock": False})
        self.assertNotIn("notify", cli.build_parser().format_help())  # a hidden command

    def test_the_generated_unit_calls_it_the_way_it_is_defined(self):
        from smartsnap import render
        exec_start = render.render_units()["smartsnap-notify@.service"].split("ExecStart=")[1].split("\n")[0]
        self.assertEqual(exec_start, render.INSTALL_BIN + " notify --unit %i")


class CheckBase(World):
    """What both check test classes share (a class with tests would be run again by its subclass)."""

    def setUp(self):
        super().setUp()
        # The free space of the real temporary directory must not decide the outcome.
        patcher = mock.patch.object(check, "pool_usage",
                                    lambda ctx: {"pool_free_bytes": 500 << 30, "pool_used_bytes": 1 << 30})
        patcher.start()
        self.addCleanup(patcher.stop)

    def runner(self, enabled=True):
        return FakeRunner([(["systemctl", "is-enabled", "smartsnap-snapshot.timer"],
                            0 if enabled else 1, "enabled\n" if enabled else "disabled\n", "")])

    def set_state(self, local=None, targets=None):
        s = state.empty_state()
        s["local"].update(local or {})
        s["targets"].update(targets or {})
        os.makedirs(os.path.dirname(self.state_path), exist_ok=True)
        with open(self.state_path, "w") as fh:
            json.dump(s, fh)

    def healthy(self, **over):
        local = {"last_ok": True, "last_success": stamp(HOUR), "last_attempt": stamp(HOUR),
                 "pool_free_bytes": 500 << 30}
        local.update(over)
        self.set_state(local, {LUKS: {"last_success": stamp(2 * HOUR), "free_bytes": 500 << 30}})

    def problems(self, cfg=None, runner=None):
        cfg = cfg or config.Config(targets=[DISK])
        return check.check_problems(self.ctx(runner or self.runner(), cfg))



class CheckTests(CheckBase):
    def test_a_healthy_system_has_no_problems(self):
        self.healthy()
        self.assertEqual(self.problems(), [])

    def test_no_state_yet(self):
        self.assertTrue([p for p in self.problems() if "no successful local snapshot" in p])

    def test_the_local_snapshot_is_too_old(self):
        self.healthy(last_success=stamp(30 * HOUR))
        p = self.problems()
        self.assertEqual(len(p), 1)
        self.assertIn("30 hour(s) old", p[0])

    def test_age_in_days_for_long_periods(self):
        self.healthy(last_success=stamp(72 * HOUR))
        self.assertIn("3 day(s) old", self.problems()[0])

    def test_a_failed_last_attempt_names_the_reason(self):
        self.healthy(last_ok=False, last_error="btrbk failed (exit 2): no space")
        p = self.problems()
        self.assertEqual(len(p), 1)
        self.assertIn("the last snapshot attempt failed: btrbk failed (exit 2): no space", p[0])

    def test_the_timer_that_is_not_enabled(self):
        self.healthy()
        p = self.problems(runner=self.runner(enabled=False))
        self.assertEqual(len(p), 1)
        self.assertIn("nothing takes the hourly snapshots", p[0])
        self.assertIn("--enable-timers", p[0])

    def test_no_systemctl_is_not_a_problem_of_its_own(self):
        self.healthy()

        class NoSystemctl(FakeRunner):
            def run(self, argv, **kw):
                raise errors.Failure("command not found: systemctl")
        self.assertEqual(self.problems(runner=NoSystemctl([])), [])

    def test_low_free_space_on_the_pool(self):
        self.healthy()
        with mock.patch.object(check, "pool_usage", lambda ctx: {"pool_free_bytes": 5 << 30, "pool_used_bytes": 1}):
            p = self.problems()
        self.assertEqual(len(p), 1)
        self.assertIn("only 5.0 GiB are free", p[0])

    def test_no_enrolled_disk(self):
        self.healthy()
        p = self.problems(config.Config())
        self.assertEqual(p, ["no backup disk is enrolled: the snapshots exist only on this machine"])

    def test_a_disk_that_was_never_backed_up(self):
        self.healthy()
        os.remove(self.state_path)
        self.set_state({"last_ok": True, "last_success": stamp(HOUR)})
        p = self.problems()
        self.assertEqual(len(p), 1)
        self.assertIn("backup disk disk-a (%s) has never been backed up" % LUKS, p[0])

    def test_a_disk_with_an_old_backup(self):
        self.set_state({"last_ok": True, "last_success": stamp(HOUR)},
                       {LUKS: {"last_success": stamp(10 * 24 * HOUR), "free_bytes": 500 << 30}})
        p = self.problems()
        self.assertEqual(len(p), 1)
        self.assertIn("backup disk disk-a: the last backup is 10 day(s) old (the limit is 7 days)", p[0])

    def test_each_disk_is_judged_by_its_own_entry(self):
        other = config.Target("11111111-2222-3333-4444-555555555555", DISK.btrfs_uuid, "disk-b")
        self.set_state({"last_ok": True, "last_success": stamp(HOUR)},
                       {LUKS: {"last_success": stamp(2 * HOUR), "free_bytes": 500 << 30},
                        other.luks_uuid: {"last_success": stamp(20 * 24 * HOUR)}})
        p = self.problems(config.Config(targets=[DISK, other]))
        self.assertEqual(len(p), 1)  # the fresh disk does not make the one in the cabinet look fresh
        self.assertIn("disk-b", p[0])
        self.assertNotIn("disk-a", p[0])

    def test_low_free_space_on_a_disk_after_its_last_backup(self):
        self.set_state({"last_ok": True, "last_success": stamp(HOUR)},
                       {LUKS: {"last_success": stamp(HOUR), "free_bytes": 3 << 30}})
        p = self.problems()
        self.assertEqual(len(p), 1)
        self.assertIn("only 3.0 GiB free after the last backup", p[0])

    def test_the_limits_come_from_the_configuration(self):
        self.healthy(last_success=stamp(2 * HOUR))
        cfg = config.Config(targets=[DISK], check=config.CheckCfg(min_free_local_gib=10 ** 6))
        self.assertTrue([p for p in self.problems(cfg) if "free on" in p])

    def test_exclusions_that_became_plain_directories(self):
        self.healthy()
        plain = os.path.join(self.root, "excluded")
        os.makedirs(plain)

        class ShowFails(FakeRunner):
            def run(self, argv, **kw):
                if list(argv)[:3] == ["btrfs", "subvolume", "show"]:
                    return type(self).__mro__[1].run(self, ["x"], **kw) if False else \
                        __import__("smartsnap").runner.CommandResult(list(argv), 1, "", "not a subvolume")
                return super().run(argv, **kw)
        runner = ShowFails([(["systemctl", "is-enabled", "smartsnap-snapshot.timer"], 0, "enabled\n", "")])
        cfg = config.Config(targets=[DISK], excludes=[config.Exclude(plain)])
        p = check.check_problems(self.ctx(runner, cfg))
        self.assertEqual(len(p), 1)
        self.assertIn("plain directory again", p[0])

    def test_a_malformed_stamp_counts_as_missing(self):
        self.healthy(last_success="yesterday")
        self.assertTrue([p for p in self.problems() if "no successful local snapshot" in p])


class CheckCommandTests(CheckBase):
    def run_cmd(self, runner=None, cfg=None):
        args = cli.build_parser().parse_args(["check"])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = check.cmd_check(self.ctx(runner or self.runner(), cfg or config.Config(targets=[DISK])), args)
        return code, out.getvalue()

    def test_nothing_to_report_exits_0(self):
        self.healthy()
        code, out = self.run_cmd()
        self.assertEqual((code, out.strip()), (0, "check: nothing to report"))

    def test_a_problem_makes_the_unit_fail_so_that_the_notification_goes_out(self):
        self.healthy(last_success=stamp(40 * HOUR))
        code, out = self.run_cmd()
        self.assertEqual(code, errors.EXIT_FAILED)
        self.assertIn("problem: the last successful local snapshot is 40 hour(s) old", out)
        self.assertTrue(out.strip().splitlines()[-1].startswith("check: 1 problem"))

    def test_the_last_lines_of_the_output_are_what_the_notification_shows(self):
        self.healthy(last_success=stamp(40 * HOUR))
        _, out = self.run_cmd()
        shown = out.strip().splitlines()[-notify.BODY_LINES:]
        self.assertTrue([l for l in shown if l.startswith("problem:")])

    def test_profile(self):
        self.assertIs(cli.build_parser().parse_args(["check"]).profile, cli.READS)


if __name__ == "__main__":
    unittest.main()
