import datetime
import json
import os
import unittest
from unittest import mock

import helpers
from helpers import FIXED_NOW, FakeRunner
from smartsnap import check, cli, config, errors, notify, state


class World(helpers.World):
    def setUp(self):
        super().setUp()
        self.put("/etc/passwd", helpers.PASSWD)
        self.state_path = self.path("/var/lib/smartsnap/state.json")
        self.mkdir(helpers.POOL)

    def ctx(self, runner, cfg=None, **kw):
        return self.make_ctx(runner, cfg, **kw)


LUKS = "b9b80d18-072c-45b0-b7c7-df942d5f3c1b"



DISK = config.Target(LUKS, "fb6940c7-716a-4e33-8975-a1384c9c7ae1", "disk-a")



HOUR = datetime.timedelta(hours=1)



def stamp(delta):
    return (FIXED_NOW - delta).strftime("%Y-%m-%dT%H:%M:%SZ")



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

        self.assertEqual(self.problems(runner=FakeRunner([], missing=["systemctl"])), [])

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

        runner = FakeRunner([(["systemctl", "is-enabled", "smartsnap-snapshot.timer"], 0, "enabled\n", ""),
                             (["btrfs", "subvolume", "show"], 1, "", "not a subvolume")])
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
        result = helpers.call(check.cmd_check, self.ctx(runner or self.runner(), cfg or config.Config(targets=[DISK])), args)
        return result.code, result.out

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
