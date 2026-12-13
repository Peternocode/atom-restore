"""restore_abandon.py: `restore system --abandon` (ADR-0119), through the command on the recorded fresh system
(fresh_system.Fresh)."""
import argparse
import json
import os
import sys
import zipfile
from unittest import mock

import helpers
from fresh_system import Fresh, RestoreWorld

from smartsnap import continuation, errors, restore_system

POOL = helpers.POOL
STATE = POOL + "/.atom-restore-restore/"


class AbandonTests(RestoreWorld):
    def abandon(self, runner=None, answers=(True,), **flags):
        asked = []

        def ask(question):
            asked.append(question.split(" [")[0])
            return {True: "y", False: "n"}[answers[len(asked) - 1]]
        args = argparse.Namespace(**dict(dict(abandon=True, backup_root=None, device=None, passphrase_file=None,
                                              date=None), **flags))
        runner = runner or Fresh(self, pool_mounted=True)
        out = helpers.call(restore_system.cmd_restore_system, self.make_ctx(runner, helpers.config.Config(pool=POOL)), args,
                           line=ask)
        return out, asked, runner

    def through_a(self):
        """A run that went through phase A to its reboot (the one `Apply?` of ADR-0132): a record, the copy of A0, and
        the entry of the continuation."""
        tool = self.put("/run/media/backup/atom-restore/atom-restore", "")
        with zipfile.ZipFile(tool, "w") as z:
            z.writestr("__main__.py", "")
        self.put("/usr/bin/konsole", "")
        runner = Fresh(self, pool_mounted=True)
        runner.disk_source = "/dev/mapper/atom-restore-backup"
        with mock.patch.object(continuation, "built_file", return_value=tool):
            out, _ = self.restore(runner, answers=(True,))  # `Apply?` yes; the reboot of A6 is part of it
        self.assertEqual(out.code, 0, out)
        return out, runner

    def test_without_a_restore_there_is_nothing_to_abandon(self):
        out, asked, _ = self.abandon()
        self.assertEqual((out.code, asked), (0, []))
        self.assertIn("nothing to abandon", out.out)

    def test_it_says_what_stays_removes_the_entry_and_moves_the_record_aside(self):
        self.through_a()
        self.assertTrue(os.path.exists(self.path(continuation.AUTOSTART)))
        out, asked, runner = self.abandon()
        self.assertEqual(out.code, 0, out)
        self.assertEqual(asked, ["Abandon this restore? The changes made stay."])
        self.assertIn("they stay as they are", out.out)
        self.assertIn("To go back to the system as it was before this restore:", out.out)
        self.assertFalse(os.path.exists(self.path(continuation.AUTOSTART)))
        self.assertFalse(os.path.exists(self.path(STATE + "state.json")))
        moved = [n for n in os.listdir(self.path(POOL)) if n.startswith(".atom-restore-restore.abandoned-")]
        self.assertEqual(len(moved), 1)
        self.assertTrue(os.path.exists(self.path(POOL + "/" + moved[0] + "/state.json")))
        self.assertFalse(os.path.exists(self.path(POOL + "/" + moved[0] + "/atom-restore")))  # the copy of the tool is gone
        self.assertEqual(runner.mutating_calls(), [])  # nothing of the system is touched

    def test_declining_changes_nothing(self):
        self.through_a()
        out, _, _ = self.abandon(answers=(False,))
        self.assertIsInstance(out.code, errors.Declined)
        self.assertTrue(os.path.exists(self.path(continuation.AUTOSTART)))
        self.assertTrue(os.path.exists(self.path(STATE + "state.json")))

    def test_it_is_refused_in_the_middle_of_an_exchange(self):
        self.through_a()
        state = self.state()
        state["exchange_home"] = {"old": 257, "new": 302, "aside": POOL + "/home.before-restore.x"}
        state["steps"].pop("B5", None)
        self.put(STATE + "state.json", json.dumps(state))
        out, asked, _ = self.abandon()
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("exchange of home was begun and is not finished", str(out.code))
        self.assertEqual(asked, [])
        self.assertTrue(os.path.exists(self.path(STATE + "state.json")))

    def test_an_unreadable_record_does_not_keep_the_restore_alive(self):
        self.through_a()
        self.put(STATE + "state.json", "{not json")
        out, asked, _ = self.abandon()
        self.assertEqual(out.code, 0, out)
        self.assertIn("cannot be read", out.out)
        self.assertEqual(len(asked), 1)
        self.assertFalse(os.path.exists(self.path(STATE + "state.json")))

    def test_the_record_is_found_next_to_the_copy_of_the_tool_without_a_configuration(self):
        self.through_a()
        argv = [self.path(STATE + "atom-restore"), "restore", "system", "--abandon"]
        runner = Fresh(self, pool_mounted=True)
        args = argparse.Namespace(abandon=True, backup_root=None, device=None, passphrase_file=None, date=None)
        with mock.patch.object(sys, "argv", argv):
            out = helpers.call(restore_system.cmd_restore_system, self.make_ctx(runner), args, line=lambda q: "y")
        self.assertEqual(out.code, 0, out)
        self.assertFalse(os.path.exists(self.path(STATE + "state.json")))

    def test_a_disk_with_it_is_a_usage_error_of_the_command(self):
        out, _, _ = self.abandon(device="/dev/vdz2")
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("--abandon needs no backup disk", str(out.code))

    def test_a_new_restore_starts_clean_after_it(self):
        self.through_a()
        self.abandon()
        out, _ = self.restore(Fresh(self, pool_mounted=True), answers=(False,))  # a new run: `Apply?` is asked again
        self.assertIsInstance(out.code, errors.Declined)
        self.assertNotIn("in progress", out.out)


class HintTests(RestoreWorld):
    def test_the_check_after_a_reboot_names_the_command_that_stops_the_restore(self):
        runner = Fresh(self, pool_mounted=True)
        out, _ = self.restore(runner)  # through phase B, asks for the reboot
        self.assertEqual(out.code, 0, out)
        self.put("/proc/sys/kernel/random/boot_id", "boot-2\n")
        runner.subvols[POOL + "/home"]["id"] = 999
        out, _ = self.restore(runner)
        self.assertIsInstance(out.code, errors.VerificationError)
        self.assertTrue(str(out.code).endswith("to stop this restore: sudo atom-restore restore system --abandon"), out.code)
