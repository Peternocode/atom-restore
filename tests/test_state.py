import os
import tempfile
import unittest

import fuzz
import helpers
from helpers import TestCase
from smartsnap import state


class StateTests(TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self._tmp.name, "var", "lib", "atom-restore", "state.json")

    def tearDown(self):
        self._tmp.cleanup()

    def test_missing_file_is_an_empty_state(self):
        self.assertEqual(state.load_state(self.path), {"format": 2, "local": {}, "targets": {}})

    def test_update_creates_directory_and_keeps_other_entries(self):
        state.update_state(self.path, lambda s: s["local"].update(last_ok=True))
        state.update_state(self.path, lambda s: s["targets"].update({"uuid-a": {"name": "disk-a"}}))
        got = state.load_state(self.path)
        self.assertEqual((got["local"], got["targets"]), ({"last_ok": True}, {"uuid-a": {"name": "disk-a"}}))
        self.assertEqual(os.listdir(os.path.dirname(self.path)), ["state.json"])  # no temporary file left
        self.assertEqual(os.stat(self.path).st_mode & 0o7777, 0o644)

    def test_a_damaged_file_is_set_aside_and_a_new_one_started(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "w") as fh:
            fh.write("{ not json")
        with self.assertLogs("atom-restore", "WARNING") as logs:
            self.assertEqual(state.load_state(self.path)["local"], {})
        self.assertIn("is damaged", logs.output[0])
        with open(self.path + ".damaged") as fh:
            self.assertEqual(fh.read(), "{ not json")

    def test_wrong_shape_or_version_counts_as_damaged(self):
        os.makedirs(os.path.dirname(self.path))
        for text in ('[]', '{"version": 99, "local": {}, "targets": {}}', '{"version": 1, "local": 5, "targets": {}}'):
            with open(self.path, "w") as fh:
                fh.write(text)
            with self.assertLogs("atom-restore", "WARNING"):
                self.assertEqual(state.load_state(self.path), state.empty_state(), text)

    def test_a_mutation_that_raises_writes_nothing(self):
        state.update_state(self.path, lambda s: s["local"].update(a=1))

        def bad(s):
            s["local"]["a"] = 2
            raise RuntimeError("no")
        with self.assertRaises(RuntimeError):
            state.update_state(self.path, bad)
        self.assertEqual(state.load_state(self.path)["local"], {"a": 1})

class FuzzTests(fuzz.ModuleRows, helpers.TestCase):
    module = "state"


if __name__ == "__main__":
    unittest.main()
