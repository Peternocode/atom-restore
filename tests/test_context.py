import os
import tempfile
import unittest

import helpers
from helpers import FakeRunner, TestCase
from smartsnap import config, context, errors


class HostTests(TestCase):
    def test_read_text_missing_is_none(self):
        self.assertIsNone(context.Host("/").read_text("/nonexistent/file"))

    def test_permission_denied(self):
        if os.geteuid() == 0:
            self.skipTest("root can read everything")
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "secret")
            with open(p, "w") as fh:
                fh.write("x")
            os.chmod(p, 0)
            h = context.Host("/")
            with self.assertRaises(errors.Failure):
                h.read_text(p)
            self.assertIsNone(h.read_text(p, soft=True))

class FsUsageTests(helpers.World):
    def test_used_and_free_bytes_of_the_file_system_at_a_path_of_the_system(self):
        self.mkdir("/run/smartsnap/target")
        usage = context.fs_usage(self.make_ctx(FakeRunner([])), "/run/smartsnap/target")
        self.assertEqual(sorted(usage), ["free_bytes", "used_bytes"])
        self.assertGreater(usage["free_bytes"], 0)
        self.assertGreaterEqual(usage["used_bytes"], 0)

    def test_nothing_when_the_path_cannot_be_read(self):
        self.assertEqual(context.fs_usage(self.make_ctx(FakeRunner([])), "/nowhere"), {})

    def test_the_pool_keeps_its_figures_under_its_own_names(self):
        self.mkdir(helpers.POOL)
        usage = context.pool_usage(self.make_ctx(FakeRunner([]), config.Config()))
        self.assertEqual(sorted(usage), ["pool_free_bytes", "pool_used_bytes"])


class UnitEnabledTests(helpers.World):
    def ask(self, rule=None, missing=()):
        runner = FakeRunner([(["systemctl", "is-enabled"], *rule)] if rule else [], missing=missing)
        return context.unit_enabled(self.make_ctx(runner), "x.timer"), runner

    def test_the_answer_of_systemd_when_the_unit_is_enabled(self):
        for answer in ("enabled", "enabled-runtime"):
            state, runner = self.ask((0, answer + "\n", ""))
            self.assertEqual(state, answer)
            self.assertEqual(runner.calls, [(["systemctl", "is-enabled", "x.timer"], False)])  # a question, not a change

    def test_empty_when_it_is_not_enabled(self):
        for rule in ((1, "disabled\n", ""), (4, "", "not found"), (0, "static\n", ""), (0, "masked\n", "")):
            self.assertEqual(self.ask(rule)[0], "", rule)

    def test_none_when_there_is_no_systemctl_to_ask(self):
        self.assertIsNone(self.ask(missing=["systemctl"])[0])


if __name__ == "__main__":
    unittest.main()
