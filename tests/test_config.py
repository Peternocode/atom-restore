import json
import os
import tempfile
import unittest

import fuzz
import helpers
from smartsnap import config, errors

LUKS = "b9b80d18-072c-45b0-b7c7-df942d5f3c1b"
BTRFS = "fb6940c7-716a-4e33-8975-a1384c9c7ae1"


class ConfigTests(helpers.TestCase):
    def test_defaults(self):
        c = config.Config()
        # spec 5.1
        self.assertEqual((c.pool, c.subvolumes, c.mirror.target_keep, c.mirror.send_every),
                         ("/var/mnt/btr_pool", ["home", "var"], "1d", "daily"))
        self.assertEqual(c.check.max_backup_age_days, 7)

    def test_from_dict(self):
        c = config.config_from_dict({
            "pool": "/p", "user": "pedro",
            "mirror": {"target_keep": "latest"},
            "target": [{"luks_uuid": LUKS, "btrfs_uuid": BTRFS, "name": "disk-a"}],
            "exclude": [{"path": "/x", "nocow": True}],
        })
        self.assertEqual((c.pool, c.user, c.mirror.target_keep, c.mirror.send_every), ("/p", "pedro", "latest", "daily"))
        self.assertEqual(c.targets[0].name, "disk-a")
        self.assertTrue(c.excludes[0].nocow)

    def test_unknown_keys_rejected(self):
        for bad in ({"poool": "x"}, {"mirror": {"keep": "1d"}}, {"target": [{"name": "x"}]}):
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
                    {"mirror": {"target_keep": 2}}, {"check": {"max_backup_age_days": "7"}},
                    {"check": {"min_free_local_gib": True}}, {"exclude": [{"path": "/x", "nocow": "yes"}]},
                    {"target": [{"luks_uuid": 1, "btrfs_uuid": BTRFS, "name": "a"}]},
                    {"target": {"luks_uuid": LUKS}}, {"mirror": 5}):
            with self.assertRaises(errors.Failure, msg=str(bad)):
                config.config_from_dict(bad)

    def test_dot_names_and_dot_paths_are_rejected(self):
        for bad in ({"subvolumes": [".."]}, {"subvolumes": ["."]}, {"snapshot_dir": ".."},
                    {"pool": "/var/mnt/../etc"}, {"pool": "/var/./mnt"},
                    {"target": [{"luks_uuid": LUKS, "btrfs_uuid": BTRFS, "name": ".."}]}):
            with self.assertRaises(errors.Failure, msg=str(bad)):
                config.config_from_dict(bad)

    def test_other_values(self):
        for bad in ({"user": "pedro\nroot"}, {"user": "Pe dro"}, {"check": {"min_free_local_gib": -1}},
                    {"mirror": {"target_keep": "forever"}}, {"mirror": {"target_keep": "2d\nsnapshot_create no"}},
                    {"mirror": {"send_every": "daily\nExecStart=/bin/sh"}}, {"mirror": {"send_every": "%h"}},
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
        self.assertEqual(config.load_config("/nonexistent/config.json"), config.Config())

    def test_load_json_of_format_1(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "config.json")
            with open(p, "w") as fh:
                fh.write(helpers.config_json(pool="/q", user="u", exclude=[{"path": "/e"}]))
            c = config.load_config(p)
            self.assertEqual((c.pool, c.user, c.excludes[0].path), ("/q", "u", "/e"))
            for bad in ("pool = = 1\n", '{"pool": "/q"}\n', '{"format": 2}\n', "[]\n"):
                with self.subTest(text=bad), open(p, "w") as fh:
                    fh.write(bad)
                with self.assertRaises(errors.Failure):
                    config.load_config(p)

    def test_written_through_the_model_with_every_key_and_read_back_the_same(self):
        """ADR-0083: commands write the file from the model; `user` is left out while it is unset."""
        cfg = config.Config(user="pedro", targets=[config.Target(LUKS, BTRFS, "a")], excludes=[config.Exclude("/x")])
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "etc", "config.json")
            config.save_config(p, cfg)
            self.assertEqual(config.load_config(p), cfg)
            with open(p, encoding="utf-8") as fh:
                data = json.load(fh)
            self.assertEqual(sorted(data), ["blackbox", "check", "exclude", "format", "mirror", "pool", "snapshot_dir",
                                            "subvolumes", "target", "user"])
            self.assertEqual(data["format"], 1)
            self.assertEqual(os.stat(p).st_mode & 0o777, 0o644)
            config.save_config(p, config.Config())
            with open(p, encoding="utf-8") as fh:
                self.assertNotIn("user", json.load(fh))

    def test_an_invalid_configuration_is_never_written(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "config.json")
            config.save_config(p, config.Config(user="pedro"))
            with self.assertRaises(errors.Failure):
                config.update_config(p, lambda c: config.Config(pool="relative"))
            self.assertEqual(config.load_config(p).user, "pedro")

    def test_an_update_that_changes_nothing_writes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "config.json")
            self.assertEqual(config.update_config(p, lambda c: None), config.Config())
            self.assertFalse(os.path.exists(p))


class FuzzTests(fuzz.ModuleRows, helpers.TestCase):
    module = "config"


if __name__ == "__main__":
    unittest.main()
