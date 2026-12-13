"""wayback.py: step A0, the pinned copy and the lines of return, and C6, the check of the outcome (spec 7.2,
ADR-0106, ADR-0108), through `restore system` on the recorded fresh system (fresh_system.Fresh)."""
import argparse
import json
import os
import sys
import types
import zipfile
from unittest import mock

import helpers
from fresh_system import Fresh, PowerCut, RestoreWorld

from smartsnap.text import human_size
from smartsnap import continuation, errors, progress, restore_system, wayback

sys.path.insert(0, os.path.join(helpers.ROOT, "vmtests"))
import scenario  # noqa: E402

STATE = helpers.POOL + "/.atom-restore-restore/"
COMMIT = "aa669eff4ea5c1f97c6c816c8d5d2abb5314e9afa3b966c0100e3e65f8040c71"
ORIGIN = "/sysroot/ostree/deploy/default/deploy/%s.1.origin" % COMMIT


class WayBackTests(RestoreWorld):
    def test_the_copy_is_made_and_pinned_before_anything_else_of_the_restore_is_written(self):
        runner = Fresh(self, pool_mounted=True)
        out, asked = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertEqual(asked, ["Apply?"])  # the pool, the copy and phase A are one question (ADR-0132)
        self.assertEqual([c for c in runner.mutating_calls() if c[0] != "mkdir"][:2], [
            ["ostree", "admin", "deploy", "--os=default", "--origin-file=" + ORIGIN, "--karg-proc-cmdline",
             "--retain", "--not-as-default", COMMIT],
            ["ostree", "admin", "pin", "1"]])
        self.assertIn("sudo mv -T --exchange %s/home" % helpers.POOL, out.out)

    def test_the_plan_of_the_copy_names_the_size_of_the_difference_that_was_measured(self):
        runner = Fresh(self, pool_mounted=True)
        out, _ = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        size = self.state()["difference_size"]
        self.assertEqual(sorted(size), ["aside", "taken"])
        self.assertIn("this restore puts %s from the backup in place of this system and sets %s of what is here aside"
                      % (human_size(size["taken"]), human_size(size["aside"])), out.out)

    def stopped_after_deploy(self):
        """A runner that loses the power as `ostree admin deploy` returns: the copy exists, nothing of it is recorded
        by the run. (ADR-0121)"""
        runner = Fresh(self, pool_mounted=True)
        runner.cut_after = ["ostree", "admin", "deploy"]
        with self.assertRaises(PowerCut):
            self.restore(runner)
        return runner

    def test_what_the_system_held_is_recorded_before_the_command(self):
        runner = Fresh(self, pool_mounted=True, fail=["ostree", "admin", "deploy"])
        out, _ = self.restore(runner)
        self.assertNotEqual(out.code, 0)
        record = self.state()["wayback"]
        self.assertEqual(record["checksum"], COMMIT)
        self.assertEqual(len(record["known"]), len(set(record["known"])))
        self.assertNotIn("copy", record)

    def test_a_copy_that_the_run_did_not_record_is_adopted_and_not_made_again(self):
        runner = self.stopped_after_deploy()
        self.assertEqual([c["pinned"] for c in runner.copies], [False])
        self.assertNotIn("copy", self.state()["wayback"])
        out, _ = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertEqual([c["pinned"] for c in runner.copies], [True])  # the same one, now pinned
        self.assertEqual(self.state()["wayback"]["copy"], runner.copies[0]["id"])

    def test_two_candidates_stop_the_restore_and_make_nothing(self):
        runner = self.stopped_after_deploy()
        runner.copies.append(dict(runner.copies[0], id=runner.copies[0]["id"] + "x", serial=9))  # what an update made
        out, _ = self.restore(runner)
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("2 deployments of the system look like the copy this restore made", str(out.code))
        self.assertEqual(len(runner.copies), 2)
        self.assertNotIn("copy", self.state()["wayback"])

    def test_the_entry_of_the_continuation_exists_before_the_copy_is_made(self):
        """ADR-0118: the copy inherits the /etc of the moment, so the entry is written before `ostree admin deploy`."""
        tool = self.put("/run/media/backup/atom-restore/atom-restore", "")
        with zipfile.ZipFile(tool, "w") as z:  # the built file is a zipapp
            z.writestr("__main__.py", "")
        self.put("/usr/bin/konsole", "")
        runner = Fresh(self, pool_mounted=True, fail=["ostree", "admin", "deploy"])
        runner.disk_source = "/dev/mapper/atom-restore-backup"
        with mock.patch.object(continuation, "built_file", return_value=tool):
            out, _ = self.restore(runner)
        self.assertNotEqual(out.code, 0)
        self.assertEqual(runner.copies, [])  # no copy: the entry was there first
        self.assertIn("restore system --device /dev/disk/by-uuid/", self.read(continuation.AUTOSTART))
        self.assertTrue(os.path.exists(self.path(STATE + "atom-restore")))

    def test_a_finished_restore_says_so_without_the_disk(self):
        self.put(STATE + "outcome.json", "{}")
        self.put(STATE + "state.json", json.dumps({"format": 1, "steps": {}, "started": "2026-11-15T10:00:00Z"}))
        runner = Fresh(self, pool_mounted=True)
        out = helpers.call(restore_system.cmd_restore_system, self.make_ctx(runner, helpers.config.Config(pool=helpers.POOL)),
                           argparse.Namespace(backup_root=None, device="/dev/vdz2", passphrase_file=None, date=None),
                           line=lambda q: None)
        self.assertEqual(out.code, 0, out)
        self.assertIn("the restore of 2026-11-15 is finished; nothing to continue", out.out)
        self.assertEqual(runner.calls, [])  # no cryptsetup, no mount, no question

    def test_a_finished_restore_is_found_next_to_the_copy_of_the_tool_when_there_is_no_configuration(self):
        self.put(STATE + "outcome.json", "{}")
        argv = [self.path(STATE + "atom-restore"), "restore", "system", "--device", "/dev/vdz2"]
        runner = Fresh(self)
        with mock.patch.object(sys, "argv", argv):
            out = helpers.call(restore_system.cmd_restore_system, self.make_ctx(runner),
                               argparse.Namespace(backup_root=None, device="/dev/vdz2", passphrase_file=None, date=None),
                               line=lambda q: None)
        self.assertEqual(out.code, 0, out)
        self.assertIn("the restore is finished; nothing to continue", out.out)
        self.assertEqual(runner.calls, [])

    def test_the_booted_copy_says_what_it_is(self):
        runner = Fresh(self, pool_mounted=True)
        out, _ = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertNotIn("This is the copy of the system from before the restore", out.out)
        runner.copies[0]["booted"] = True  # the person booted the copy (the way back)
        self.put("/proc/sys/kernel/random/boot_id", "boot-2\n")
        out, _ = self.restore(runner)
        self.assertIn("This is the copy of the system from before the restore, not the restored system.", out.out)

    def test_a_copy_that_this_restore_did_not_record_is_said_and_not_removed(self):
        runner = self.stopped_after_deploy()
        runner.copies.append(dict(runner.copies[0], id=runner.copies[0]["id"] + "x", serial=9))
        ctx = self.make_ctx(runner, helpers.config.Config(pool=helpers.POOL))
        p = progress.Progress(ctx, helpers.POOL)
        p.load()
        self.assertEqual(wayback.unrecorded_copies(ctx, p), [c["id"] for c in runner.copies])
        out = helpers.call(wayback.say_unrecorded_copies, ctx, p)
        self.assertIn("did not record and that is not pinned stays in the boot menu", out.out)
        runner.copies[0]["pinned"] = True
        self.assertEqual(wayback.unrecorded_copies(ctx, p), [runner.copies[1]["id"]])
        self.assertEqual(runner.mutating_calls(), [["ostree", "admin", "deploy", "--os=default", "--origin-file=" + ORIGIN,
                                                    "--karg-proc-cmdline", "--retain", "--not-as-default", COMMIT]])

    def test_declining_the_copy_stops_the_restore(self):
        runner = Fresh(self, pool_mounted=True)
        out, _ = self.restore(runner, answers=(False,))
        self.assertIsInstance(out.code, errors.Declined)
        self.assertEqual(runner.mutating_calls(), [])

    def test_a_deployment_that_waits_for_the_next_boot_stops_before_the_copy(self):
        runner = Fresh(self, pool_mounted=True)
        runner.staged = "ostree-image-signed:docker://ghcr.io/ublue-os/bazzite-nvidia-open:stable"
        out, _ = self.restore(runner)
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("restart first", str(out.code))
        self.assertEqual(runner.mutating_calls(), [])

    def test_the_outcome_is_said_and_written_after_the_last_reboot(self):
        self.put("/proc/sys/kernel/random/boot_id", "boot-1\n")
        self.put("/etc/passwd", self.read("/etc/passwd"))
        runner = Fresh(self, pool_mounted=True)
        first, _ = self.restore(runner)
        self.assertEqual(first.code, 0, first)
        # before the restart: how to hold the menu, and the entry of the copy by its number in the list
        self.assertIn("press the Up arrow", first.out.split("Keep these lines")[1])
        self.assertIn("(ostree:1), the pinned copy", first.out.split("Keep these lines")[1])
        self.assertIn("sudo ostree admin set-default 1", first.out)  # else the last restart leaves the copy
        self.put("/proc/sys/kernel/random/boot_id", "boot-2\n")
        out, _ = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertIn("Outcome (C6):", out.out)
        self.assertIn("graphical login: ok, reached", out.out)
        self.assertIn("failed units: ok, none new", out.out)
        self.assertIn("are not checked", out.out)
        written = json.loads(self.read(STATE + "outcome.json"))
        self.assertEqual([c["name"] for c in written["checks"]], ["graphical login", "failed units", "home"])
        self.assertEqual(written["copy"], "default-%s.2" % COMMIT)

class ReturnLines(helpers.TestCase):
    def test_the_steps_are_numbered_one_after_another(self):
        """Found by the dry run on the host, 2026-12-08: home and var were both step 3."""
        for state, last in (({}, "5. restart"), ({"exchange_home": {"aside": "/p/home.old"}}, "4. restart")):
            with self.subTest(state=state):
                ctx = types.SimpleNamespace(cfg=types.SimpleNamespace(pool="/p"))
                lines = wayback.return_lines(ctx, types.SimpleNamespace(state=state, directory="/p/.atom-restore-restore"))
                numbers = [line.strip().split(".", 1)[0] for line in lines if line.strip()[:1].isdigit()]
                self.assertEqual(numbers, [str(n) for n in range(1, len(numbers) + 1)])
                self.assertEqual(lines[-1].strip(), last)


class FollowedByTheVMTest(helpers.TestCase):
    def test_the_vm_test_reads_the_commands_and_the_entry_from_what_is_printed(self):
        copy = {"id": "c"}
        state = {"wayback": {"copy": "c"}, "exchange_home": {"aside": "/p/home.old"}, "exchange_var": {"aside": "/p/var.old"}}
        ctx = types.SimpleNamespace(cfg=types.SimpleNamespace(pool="/p"))
        with mock.patch.object(wayback, "deployments", lambda _: [{"id": "new"}, {"id": "old"}, copy]):
            printed = "\r\n".join(wayback.return_lines(ctx, types.SimpleNamespace(state=state, directory="/p/.atom-restore-restore")))
        self.assertEqual(scenario.way_back(printed + "\r\nuntil you unpin it: sudo ostree admin pin --unpin 2\r\n"), (
            ["ostree admin set-default 2", "mv -T --exchange /p/home /p/home.old",
             "mv -T --exchange /p/var /p/var.old"], 2))


class Fixed:
    """The record of a restore as C6 reads it: the state, where `outcome.json` goes, and nothing else."""

    def __init__(self, **record):
        self.state, self.directory = {"wayback": record}, STATE.rstrip("/")


class HomeCheckTests(helpers.World):
    """ADR-0108: after the last reboot the user's home is there and is the user's; `/home` is `/var/home` (3.1)."""

    def ask(self, passwd, make=None):
        self.put("/etc/passwd", passwd)
        if make:
            self.mkdir(make)
        return wayback._home(self.make_ctx(helpers.FakeRunner([]), helpers.config.Config(user="tester")))

    def line(self, uid=None, home="/home/tester"):
        return "root:x:0:0::/root:/bin/bash\ntester:x:%d:%d::%s:/bin/bash\n" % (
            os.getuid() if uid is None else uid, os.getgid(), home)

    def test_a_home_that_is_there_and_the_users_passes(self):
        found = self.ask(self.line(), make="/var/home/tester")
        self.assertEqual((found["passed"], found["detail"]), (True, "/var/home/tester is the user's"))

    def test_a_home_outside_of_home_is_taken_as_written(self):
        self.assertIs(self.ask(self.line(home="/srv/tester"), make="/srv/tester")["passed"], True)

    def test_no_directory_a_file_or_another_owner_does_not_pass(self):
        self.assertIs(self.ask(self.line())["passed"], False)
        self.put("/var/home/tester", "a file")
        self.assertIs(self.ask(self.line())["passed"], False)
        os.remove(self.path("/var/home/tester"))
        self.assertIs(self.ask(self.line(uid=os.getuid() + 1), make="/var/home/tester")["passed"], False)

    def test_a_user_that_is_not_there_or_a_short_line_does_not_pass(self):
        for passwd in ("root:x:0:0::/root:/bin/bash\n", "tester:x:1000\n", ""):
            found = self.ask(passwd, make="/var/home/tester")
            self.assertEqual((found["passed"], found["detail"]), (False, "the user tester is not in /etc/passwd"), passwd)


class OutcomeTests(helpers.World):
    """C6 (ADR-0106 rule 3, ADR-0108): which deployment booted and whether that was expected."""

    def say(self, booted, **record):
        self.mkdir(STATE)
        found = [{"id": i, "booted": i == booted} for i in ("new", "copy", "fresh")]
        with mock.patch.object(wayback, "deployments", return_value=found), \
                mock.patch.object(wayback, "checks", return_value=[]), \
                mock.patch.object(wayback, "say_unrecorded_copies"), \
                mock.patch.object(wayback, "return_lines", return_value=[]), \
                mock.patch.object(wayback, "_find", return_value=1):
            out = helpers.call(wayback.outcome, self.make_ctx(helpers.FakeRunner([])), Fixed(**record))
        written = json.loads(self.read(STATE + "outcome.json"))
        return out.out, written

    def test_the_expected_one_is_named_alone(self):
        out, written = self.say("new", copy="copy", expected="new")
        self.assertIn("booted: new\n", out)
        self.assertNotIn("was expected", out)
        self.assertEqual((written["booted"], written["expected"], written["copy"]), ("new", "new", "copy"))

    def test_another_entry_than_expected_is_said(self):
        out, _ = self.say("fresh", copy="copy", expected="new")
        self.assertIn("booted: fresh, but new was expected", out)

    def test_the_copy_is_said_to_be_the_system_of_before(self):
        out, _ = self.say("copy", copy="copy", expected="new")
        self.assertIn("booted: the copy of before the restore", out)


class BootedCopyTests(helpers.World):
    def say(self, *found):
        with mock.patch.object(wayback, "deployments", return_value=list(found)):
            return helpers.call(wayback.say_if_booted_copy, self.make_ctx(helpers.FakeRunner([])), Fixed(copy="copy")).out

    def test_only_the_booted_copy_is_said(self):
        self.assertIn("This is the copy", self.say({"id": "new", "booted": False}, {"id": "copy", "booted": True}))
        self.assertEqual(self.say({"id": "new", "booted": True}, {"id": "copy", "booted": False}), "")
