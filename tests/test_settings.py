"""`config list` and `config set` (spec 5.1, 8, ADR-0083): a setting changed by command and applied at once."""
import json
import unittest

import helpers
from helpers import FakeRunner
from smartsnap import cli, config, errors, render, settings

TIMER = render.UNIT_DIR + "/" + render.SEND_TIMER


class World(helpers.World):
    def setUp(self):
        super().setUp()
        self.config_path = self.put("/etc/atom-restore/config.json", helpers.config_json(user="pedro"))
        for path, text in render.render_all(config.load_config(self.config_path)).items():  # as `install` wrote them
            self.put(path, text)

    def run_cmd(self, argv, runner=None):
        runner = runner or FakeRunner([(["systemctl", "is-enabled"], 0, "enabled\n", ""), (["systemctl"], 0, "", "")])
        args = cli.build_parser().parse_args(argv)
        ctx = self.make_ctx(runner, config.load_config(self.config_path), config_path=self.config_path)
        return helpers.call(args.handler, ctx, args), runner


class SetTests(World):
    def test_the_value_is_recorded_and_the_timer_written_again_and_applied(self):
        out, runner = self.run_cmd(["config", "set", "mirror.send_every", "weekly"])
        self.assertEqual(out.code, 0, out)
        self.assertEqual(config.load_config(self.config_path).mirror.send_every, "weekly")
        self.assertIn("OnCalendar=weekly", self.read(TIMER))
        self.assertIn('mirror.send_every: "daily" -> "weekly"', out.out)
        self.assertEqual([c for c in runner.mutating_calls()],
                         [["systemctl", "daemon-reload"], ["systemctl", "restart", render.SEND_TIMER]])

    def test_the_retention_goes_into_btrbk_conf_without_a_reload(self):
        out, runner = self.run_cmd(["config", "set", "mirror.target_keep", "7d 4w"])
        self.assertEqual(out.code, 0, out)
        self.assertIn("7d 4w", self.read(render.BTRBK_CONF))
        self.assertEqual(runner.mutating_calls(), [])  # btrbk reads its configuration at every run

    def test_a_number_is_stored_as_a_number(self):
        out, _ = self.run_cmd(["config", "set", "check.max_backup_age_days", "14"])
        self.assertEqual(out.code, 0, out)
        self.assertEqual(json.loads(self.read("/etc/atom-restore/config.json"))["check"]["max_backup_age_days"], 14)

    def test_an_invalid_value_or_key_changes_nothing(self):
        before = self.read("/etc/atom-restore/config.json"), self.read(TIMER)
        for argv, error in ((["mirror.send_every", "daily; rm"], errors.Failure),
                            (["mirror.target_keep", "forever"], errors.Failure),
                            (["check.min_free_local_gib", "-1"], errors.PreconditionError),
                            (["pool", "/elsewhere"], errors.PreconditionError)):
            with self.subTest(argv=argv):
                out, runner = self.run_cmd(["config", "set"] + argv)
                self.assertIsInstance(out.code, error, out)
                self.assertEqual((self.read("/etc/atom-restore/config.json"), self.read(TIMER)), before)
                self.assertEqual(runner.mutating_calls(), [])

    def test_the_same_value_writes_nothing(self):
        out, runner = self.run_cmd(["config", "set", "mirror.send_every", "daily"])
        self.assertEqual(out.code, 0, out)
        self.assertIn("already", out.out)
        self.assertEqual(runner.mutating_calls(), [])

    def test_a_dry_run_says_what_it_would_write_and_writes_nothing(self):
        before = self.read("/etc/atom-restore/config.json")
        out, runner = self.run_cmd(["--dry-run", "config", "set", "mirror.send_every", "weekly"],
                                   FakeRunner([], dry_run=True))
        self.assertEqual(out.code, 0, out)
        self.assertIn(TIMER, out.out)
        self.assertEqual(self.read("/etc/atom-restore/config.json"), before)
        self.assertNotIn("weekly", self.read(TIMER))


class ListTests(World):
    def test_every_setting_with_its_value_and_the_defaults_marked(self):
        config.save_config(self.config_path, config.Config(user="pedro", mirror=config.Mirror(target_keep="7d")))
        out, _ = self.run_cmd(["config", "list"])
        self.assertEqual(out.code, 0, out)
        lines = out.out.splitlines()
        self.assertTrue(any(line.split() == ["mirror.target_keep", '"7d"'] for line in lines), lines)
        self.assertTrue(any(line.split() == ["mirror.send_every", '"daily"', "(default)"] for line in lines), lines)
        self.assertEqual(len([line for line in lines if line.strip().startswith(("mirror.", "check.", "blackbox."))]),
                         len(settings.settable()))
        self.assertIn("user", out.out)


if __name__ == "__main__":
    unittest.main()
