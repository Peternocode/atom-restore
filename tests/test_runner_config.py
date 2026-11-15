import os
import tempfile
import unittest

import helpers  # noqa: F401 (puts src/ on sys.path)
from smartsnap import config, errors, runner

LUKS = "b9b80d18-072c-45b0-b7c7-df942d5f3c1b"
BTRFS = "fb6940c7-716a-4e33-8975-a1384c9c7ae1"

class RunnerTests(unittest.TestCase):
    def test_success_text(self):
        r = runner.Runner().run(["echo", "hi"])
        self.assertEqual((r.returncode, r.stdout), (0, "hi\n"))

    def test_binary(self):
        r = runner.Runner().run(["printf", "a\\000b"], text=False)
        self.assertEqual(r.stdout, b"a\x00b")

    def test_failure_raises_with_stderr(self):
        with self.assertRaises(errors.Failure) as cm:
            runner.Runner().run(["sh", "-c", "echo boom >&2; exit 3"])
        self.assertIn("boom", str(cm.exception))
        self.assertIn("exit 3", str(cm.exception))

    def test_check_false_returns_code(self):
        self.assertEqual(runner.Runner().run(["false"], check=False).returncode, 1)

    def test_missing_command(self):
        with self.assertRaises(errors.Failure) as cm:
            runner.Runner().run(["definitely-not-a-command-xyz"])
        self.assertIn("not found", str(cm.exception))

    def test_shell_string_rejected(self):
        with self.assertRaises(TypeError):
            runner.Runner().run("echo hi")

    def test_no_shell_interpretation(self):
        r = runner.Runner().run(["echo", "$HOME; rm -rf /"])
        self.assertEqual(r.stdout, "$HOME; rm -rf /\n")

    def test_dry_run_skips_mutating_only(self):
        with tempfile.TemporaryDirectory() as d:
            target = os.path.join(d, "created")
            r = runner.Runner(dry_run=True)
            r.run(["touch", target], mutating=True)
            self.assertFalse(os.path.exists(target))
            self.assertEqual(r.run(["echo", "x"]).stdout, "x\n")  # read-only still runs
            runner.Runner(dry_run=False).run(["touch", target], mutating=True)
            self.assertTrue(os.path.exists(target))

    def test_locale_is_fixed(self):
        self.assertEqual(runner.Runner().run(["sh", "-c", "echo $LC_ALL"]).stdout, "C\n")

    def test_stdin_is_not_inherited(self):
        self.assertEqual(runner.Runner().run(["cat"]).stdout, "")


class ConfigTests(unittest.TestCase):
    def test_defaults(self):
        c = config.Config()
        self.assertEqual((c.pool, c.subvolumes, c.retention.local), ("/var/mnt/btr_pool", ["home", "var"], "24h 14d 4w"))
        self.assertEqual(c.check.max_backup_age_days, 7)

    def test_from_dict(self):
        c = config.config_from_dict({
            "pool": "/p", "user": "pedro",
            "retention": {"local": "1d"},
            "target": [{"luks_uuid": LUKS, "btrfs_uuid": BTRFS, "name": "disk-a"}],
            "exclude": [{"path": "/x", "nocow": True}],
        })
        self.assertEqual((c.pool, c.user, c.retention.local, c.retention.target), ("/p", "pedro", "1d", "14d 8w 6m"))
        self.assertEqual(c.targets[0].name, "disk-a")
        self.assertTrue(c.excludes[0].nocow)

    def test_unknown_keys_rejected(self):
        for bad in ({"poool": "x"}, {"retention": {"loca": "1d"}}, {"target": [{"name": "x"}]}):
            with self.assertRaises(errors.Failure, msg=str(bad)):
                config.config_from_dict(bad)

    def test_subvolumes_must_be_strings(self):
        with self.assertRaises(errors.Failure):
            config.config_from_dict({"subvolumes": "home"})

    def test_defaults_are_valid(self):
        config.validate_config(config.Config())

    def test_wrong_types_are_a_clean_error(self):
        # Each of these used to escape as a TypeError from re.match or a comparison.
        for bad in ({"pool": 5}, {"snapshot_dir": None}, {"subvolumes": ["home", 1]}, {"user": 5},
                    {"retention": {"local": 24}}, {"check": {"max_backup_age_days": "7"}},
                    {"check": {"min_free_local_gib": True}}, {"exclude": [{"path": "/x", "nocow": "yes"}]},
                    {"target": [{"luks_uuid": 1, "btrfs_uuid": BTRFS, "name": "a"}]},
                    {"target": {"luks_uuid": LUKS}}, {"retention": 5}):
            with self.assertRaises(errors.Failure, msg=str(bad)):
                config.config_from_dict(bad)

    def test_dot_names_and_dot_paths_are_rejected(self):
        for bad in ({"subvolumes": [".."]}, {"subvolumes": ["."]}, {"snapshot_dir": ".."},
                    {"pool": "/var/mnt/../etc"}, {"pool": "/var/./mnt"},
                    {"target": [{"luks_uuid": LUKS, "btrfs_uuid": BTRFS, "name": ".."}]}):
            with self.assertRaises(errors.Failure, msg=str(bad)):
                config.config_from_dict(bad)

    def test_other_values(self):
        for bad in ({"user": "pedro\nroot"}, {"user": "Pe dro"}, {"budget": {"spike_days": -1}},
                    {"exclude": [{"path": "relative"}]},
                    {"target": [{"luks_uuid": LUKS, "btrfs_uuid": BTRFS, "name": "a"},
                                {"luks_uuid": LUKS, "btrfs_uuid": BTRFS, "name": "a"}]}):
            with self.assertRaises(errors.Failure, msg=str(bad)):
                config.config_from_dict(bad)

    def test_every_field_type_has_a_check(self):
        # A new field of a new type must get a check, otherwise validation rejects every configuration.
        config.validate_config(config.Config(user="pedro", targets=[config.Target(LUKS, BTRFS, "a")],
                                             excludes=[config.Exclude("/x", True)]))

    def test_missing_file_gives_defaults(self):
        self.assertEqual(config.load_config("/nonexistent/smartsnap.toml"), config.Config())

    def test_load_toml(self):
        try:
            import tomllib  # noqa: F401
        except ImportError:
            self.skipTest("tomllib needs Python 3.11")
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "c.toml")
            with open(p, "w") as fh:
                fh.write('pool = "/q"\nuser = "u"\n[[exclude]]\npath = "/e"\n')
            c = config.load_config(p)
            self.assertEqual((c.pool, c.user, c.excludes[0].path), ("/q", "u", "/e"))
            with open(p, "w") as fh:
                fh.write("pool = = 1\n")
            with self.assertRaises(errors.Failure):
                config.load_config(p)


if __name__ == "__main__":
    unittest.main()
