"""ADR-0146: the history of commands."""
import dataclasses
import json
import os
import unittest

import helpers
from smartsnap import config, errors, history


def line(cursor, **more):
    return json.dumps(dict(more, __CURSOR=cursor)) + "\n"


class RecordTests(helpers.World):
    def run_it(self, body, notes=None):
        runner = helpers.FakeRunner([(("logger",), 0, "", "")])
        ctx = self.make_ctx(runner)
        try:
            history.around(ctx, "config set", ["config", "set", "a b"], notes or {}, body)
        finally:
            self.entries = [dict(row.split("=", 1) for row in text.splitlines()) for text in runner.inputs]

    def test_a_start_and_an_end_entry(self):
        self.run_it(lambda: 0, {"OLD": "off", "NEW": "on"})
        start, end = self.entries
        self.assertEqual((start["SYSLOG_IDENTIFIER"], start["ATOM_RESTORE_PHASE"], start["ATOM_RESTORE_ARGS"]),
                         ("atom-restore-history", "start", "config set 'a b'"))
        self.assertEqual((end["ATOM_RESTORE_PHASE"], end["ATOM_RESTORE_EXIT"], end["ATOM_RESTORE_OLD"],
                          end["ATOM_RESTORE_NEW"], end["PRIORITY"]), ("end", "0", "off", "on", "6"))
        self.assertEqual(start["MESSAGE_ID"], end["MESSAGE_ID"])
        self.assertRegex(start["MESSAGE_ID"], r"^[0-9a-f]{32}$")

    def test_a_failure_is_recorded_and_still_raised(self):
        def body():
            raise errors.Failure("first\nsecond")
        with self.assertRaises(errors.Failure):
            self.run_it(body)
        end = self.entries[1]
        self.assertEqual((end["ATOM_RESTORE_ERROR"], end["PRIORITY"]), ("first second", "3"))
        self.assertNotEqual(end["ATOM_RESTORE_EXIT"], "0")

    def test_nothing_in_a_dry_run(self):
        runner = helpers.FakeRunner([], dry_run=True)
        self.assertEqual(history.around(self.make_ctx(runner), "send", [], {}, lambda: 0), 0)
        self.assertEqual(runner.calls, [])


class BlackBoxTests(helpers.World):
    def around(self, setting):
        runner = helpers.FakeRunner([(("logger",), 0, "", ""), (("journalctl",), 0, line("a"), ""), (("sync",), 0, "", "")])
        cfg = config.Config()
        cfg = dataclasses.replace(cfg, blackbox=dataclasses.replace(cfg.blackbox, volume=setting))
        ctx = self.make_ctx(runner, cfg)
        history.around(ctx, "send", ["send"], {}, lambda: 0)
        return runner

    def test_each_entry_is_brought_to_the_box(self):
        self.put("/mnt/box/keep", "x")
        runner = self.around("/mnt/box")
        self.assertEqual(self.read("/mnt/box/atom-restore-blackbox/history.jsonl"), line("a"))
        self.assertEqual(runner.mutating_calls().count(["sync"]), 2)

    def test_off_reads_nothing(self):
        self.assertEqual({argv[0] for argv, _ in self.around("off").calls}, {"logger"})


class ExportTests(helpers.World):
    def export(self, journal):
        runner = helpers.FakeRunner([(("journalctl",), 0, journal, "")])
        path = os.path.join(self.root, "history.jsonl")
        history.export(self.make_ctx(runner), path)
        with open(path, encoding="utf-8") as fh:
            return fh.read(), runner.calls[-1][0]

    def test_only_new_entries_are_added_after_the_last_cursor(self):
        first, argv = self.export(line("a") + line("b"))
        self.assertEqual(first, line("a") + line("b"))
        self.assertNotIn("--after-cursor=b", argv)
        self.assertIn("--all", argv)
        self.assertIn("_UID=0", argv)
        second, argv = self.export(line("b") + line("c"))  # a repeat, as after an unknown cursor
        self.assertEqual(second, line("a") + line("b") + line("c"))
        self.assertEqual(argv[-1], "--after-cursor=b")

    def test_a_cut_line_is_dropped(self):
        with open(os.path.join(self.root, "history.jsonl"), "w", encoding="utf-8") as fh:
            fh.write(line("a") + '{"__CURS')
        self.assertEqual(self.export(line("b"))[0], line("a") + line("b"))


if __name__ == "__main__":
    unittest.main()
