import json
import unittest

import helpers
from helpers import FakeRunner
from smartsnap import cli, config, status

LUKS = "0e1c2d3f-4a5b-6c7d-8e9f-a0b1c2d3e4f5"
OTHER = "aaaaaaaa-4a5b-6c7d-8e9f-a0b1c2d3e4f5"
DISK_A = config.Target(LUKS, "1f2e3d4c-5b6a-7988-97a6-b5c4d3e2f101", "disk-a")
DISK_B = config.Target(OTHER, "bbbbbbbb-5b6a-7988-97a6-b5c4d3e2f101", "disk-b")
GIB = 1 << 30


def lsblk(*pairs):
    return json.dumps({"blockdevices": [{"name": d.rsplit("/", 1)[1], "path": d, "uuid": u, "fstype": "crypto_LUKS"} for d, u in pairs]})


class StatusWorld(helpers.Machine):
    def runner(self, connected=((("/dev/sdb2", LUKS)),), timers=("enabled", "enabled")):
        return FakeRunner([
            (["lsblk"], 0, lsblk(*connected), ""),
            (["systemctl", "is-enabled", "atom-restore-send.timer"], 0 if timers[0] == "enabled" else 1, timers[0] + "\n", ""),
            (["systemctl", "is-active", "atom-restore-send.timer"], 0, "active\n", ""),
            (["systemctl", "is-active", "atom-restore-check.timer"], 0, "active\n", ""),
            (["systemctl", "is-enabled", "atom-restore-check.timer"], 0 if timers[1] == "enabled" else 1, timers[1] + "\n", ""),
        ])

    def state(self, local=None, targets=None):
        self.put("/var/lib/atom-restore/state.json", json.dumps({"format": 2, "local": local or {}, "targets": targets or {}}))

    def status(self, *argv, runner=None, cfg=None):
        args = cli.build_parser().parse_args(["status"] + list(argv))
        return helpers.call(status.cmd_status, self.ctx(runner or self.runner(connected=[("/dev/sdb2", LUKS)]),
                                                        cfg or config.Config(targets=[DISK_A])), args)


GOOD_LOCAL = {"last_success": "2026-11-16T01:23:45Z", "bundle": "unchanged", "pool_used_bytes": 54 * GIB, "pool_free_bytes": 260 * GIB}
GOOD_DISK = {"name": "disk-a", "last_attempt": "2026-11-16T01:28:11Z", "last_ok": True, "last_error": None,
             "last_success": "2026-11-16T01:28:11Z", "snapshots_sent": 2, "snapshots_full": 0, "snapshots_deleted": 0,
             "used_bytes": 36 * GIB, "free_bytes": 38 * GIB}


class TextTests(StatusWorld):
    def test_a_healthy_machine(self):
        self.state(GOOD_LOCAL, {LUKS: GOOD_DISK})
        result = self.status()
        self.assertEqual(result.code, 0)
        text = result.out
        self.assertIn("last snapshot  2026-11-16T01:23:45Z, taken by send (bundle unchanged)", text)
        self.assertIn("savepoints     none", text)
        self.assertIn("pool           54 GiB used, 260 GiB free", text)
        self.assertIn("atom-restore-send.timer   enabled", text)
        self.assertIn("disk-a  LUKS %s  connected as /dev/sdb2" % LUKS, text)
        self.assertIn("last backup    2026-11-16T01:28:11Z; 2 snapshot(s) sent (0 full), 0 removed by the retention", text)
        self.assertIn("on the disk    36 GiB used, 38 GiB free", text)
        self.assertNotIn("FAILED", text)

    def test_nothing_has_run_yet(self):
        result = self.status()
        self.assertIn("no snapshot taken by send yet", result.out)
        self.assertIn("never backed up", result.out)

    def test_the_savepoints_of_this_machine(self):
        self.mkdir(helpers.POOL + "/_btrbk_snap/home-savepoint.20261118T0800")
        self.mkdir(helpers.POOL + "/_btrbk_snap/var-savepoint.20261118T0800")
        self.mkdir(helpers.POOL + "/_btrbk_snap/home.20261120T0900")
        self.assertIn("savepoints     20261118T0800\n", self.status().out)

    def test_failures_are_shown_with_their_reasons(self):
        disk = dict(GOOD_DISK, last_ok=False, last_error="the marker names another disk", last_attempt="2026-11-16T04:00:00Z")
        self.state(GOOD_LOCAL, {LUKS: disk})
        text = self.status().out
        self.assertIn("last attempt   2026-11-16T04:00:00Z FAILED: the marker names another disk", text)
        self.assertIn("last backup    2026-11-16T01:28:11Z", text)  # the last success is still shown

    def test_each_disk_by_its_own_entry_and_whether_it_is_connected(self):
        self.state(GOOD_LOCAL, {LUKS: GOOD_DISK, OTHER: dict(GOOD_DISK, name="disk-b", last_success="2026-10-01T00:00:00Z",
                                                                   last_attempt="2026-10-01T00:00:00Z")})
        text = self.status(cfg=config.Config(targets=[DISK_A, DISK_B])).out
        self.assertIn("disk-a  LUKS %s  connected as /dev/sdb2" % LUKS, text)
        self.assertIn("disk-b  LUKS %s  not connected" % OTHER, text)
        self.assertIn("last backup    2026-10-01T00:00:00Z", text)

    def test_timers_that_are_off_or_cannot_be_asked(self):
        text = self.status(runner=self.runner(timers=("disabled", "enabled"))).out
        self.assertIn("atom-restore-send.timer   disabled", text)
        runner = FakeRunner([(["lsblk"], 0, lsblk(), "")], missing=["systemctl"])
        self.assertIn("atom-restore-send.timer   unknown", self.status(runner=runner).out)

    def test_no_disk_enrolled(self):
        self.assertIn("backup disks: none enrolled", self.status(cfg=config.Config()).out)


class JsonTests(StatusWorld):
    def test_the_same_facts_for_a_program(self):
        self.state(GOOD_LOCAL, {LUKS: GOOD_DISK})
        report = json.loads(self.status("--json").out)
        self.assertEqual(sorted(report), ["blackbox", "disks", "held", "local", "savepoints", "timers"])
        self.assertEqual(report["local"]["last_success"], "2026-11-16T01:23:45Z")
        self.assertEqual(report["timers"], {"atom-restore-send.timer": "enabled", "atom-restore-check.timer": "enabled"})
        disk = report["disks"][0]
        self.assertEqual((disk["name"], disk["luks_uuid"], disk["connected_as"], disk["snapshots_sent"]), ("disk-a", LUKS, "/dev/sdb2", 2))

    def test_it_changes_nothing(self):
        runner = self.runner(connected=[("/dev/sdb2", LUKS)])
        self.status(runner=runner)
        self.assertFalse(runner.mutating_calls())


class ProfileTests(unittest.TestCase):
    def test_reads(self):
        self.assertIs(cli.build_parser().parse_args(["status"]).profile, cli.READS)


if __name__ == "__main__":
    unittest.main()


class OutcomeTests(StatusWorld):
    def test_a_timer_that_does_not_run_the_hold_and_an_old_backup_are_said(self):
        self.state(GOOD_LOCAL, {LUKS: dict(GOOD_DISK, last_success="2026-10-01T00:00:00Z")})
        self.put("/run/atom-restore.hands-off", "")
        runner = self.runner()
        runner.rules.insert(0, (("systemctl", "is-active", "atom-restore-check.timer"), 3, "inactive\n", ""))
        text = self.status(runner=runner).out
        self.assertIn("enabled, NOT running", text)
        self.assertIn("no backup starts by itself while /run/atom-restore.hands-off is there (sudo rm", text)
        self.assertIn("OLD: the last backup is more than 7 days ago", text)


class TimerOffTests(StatusWorld):
    """ADR-0142: `status` says in words that nothing sends by itself."""

    status = TextTests.status

    def test_the_warning_goes_with_a_send_timer_that_is_off_and_an_enrolled_disk(self):
        for timers, cfg, told in ((("disabled", "enabled"), None, True), (("enabled", "enabled"), None, False),
                                  (("disabled", "enabled"), config.Config(), False)):
            out = self.status(runner=self.runner(timers=timers, connected=[("/dev/sdb2", LUKS)]), cfg=cfg)
            self.assertEqual("atom-restore-send.timer is not enabled" in out.err, told, (timers, cfg))
