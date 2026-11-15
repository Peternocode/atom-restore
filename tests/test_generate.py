import configparser
import os
import tempfile
import unittest

import helpers  # noqa: F401 (puts src/ on sys.path)
from smartsnap import capture, config, errors, render

LUKS = "b9b80d18-072c-45b0-b7c7-df942d5f3c1b"
BTRFS = "fb6940c7-716a-4e33-8975-a1384c9c7ae1"


def cfg_with_target(**over):
    c = config.Config(targets=[config.Target(LUKS.upper(), BTRFS, "disk-a")])
    for k, v in over.items():
        setattr(c, k, v)
    return c


class BtrbkConfigTests(unittest.TestCase):
    def test_local_config_golden(self):
        self.assertEqual(render.render_btrbk(config.Config(), with_targets=False), (
            render.GENERATED_HEADER + "\n"
            "transaction_log         /var/log/btrbk.log\n"
            "lockfile                /run/lock/btrbk.lock\n"
            "timestamp_format        long\n"
            "snapshot_create         onchange\n"
            "snapshot_preserve_min   2d\n"
            "snapshot_preserve       24h 14d 4w\n"
            "\n"
            "volume /var/mnt/btr_pool\n"
            "  snapshot_dir _btrbk_snap\n"
            "  subvolume home\n"
            "  subvolume var\n"))

    def test_send_config_golden(self):
        self.assertEqual(render.render_btrbk(config.Config(), with_targets=True), (
            render.GENERATED_HEADER + "\n"
            "transaction_log         /var/log/btrbk.log\n"
            "lockfile                /run/lock/btrbk.lock\n"
            "timestamp_format        long\n"
            "snapshot_create         onchange\n"
            "snapshot_preserve_min   2d\n"
            "snapshot_preserve       24h 14d 4w\n"
            "incremental             yes\n"
            "target_preserve_min     no\n"
            "target_preserve         14d 8w 6m\n"
            "\n"
            "volume /var/mnt/btr_pool\n"
            "  snapshot_dir _btrbk_snap\n"
            "  subvolume home\n"
            "    target /run/smartsnap/target/bazzite_home\n"
            "  subvolume var\n"
            "    target /run/smartsnap/target/bazzite_var\n"))

    def test_local_config_has_no_target(self):
        self.assertNotIn("target", render.render_btrbk(config.Config(), with_targets=False))

    def test_both_configs_share_snapshot_settings(self):
        def snap_lines(t):
            return [l for l in t.splitlines() if l.startswith(("snapshot_", "timestamp_", "transaction_", "lockfile"))]
        self.assertEqual(snap_lines(render.render_btrbk(config.Config(), with_targets=False)),
                         snap_lines(render.render_btrbk(config.Config(), with_targets=True)))

    def test_custom_values(self):
        c = config.Config(pool="/mnt/pool", snapshot_dir="snaps", subvolumes=["home"],
                      retention=config.Retention(local="1d", target="3m"))
        t = render.render_btrbk(c, with_targets=True)
        for expected in ("volume /mnt/pool", "snapshot_dir snaps", "snapshot_preserve       1d",
                         "target_preserve         3m", "target /run/smartsnap/target/bazzite_home"):
            self.assertIn(expected, t)
        self.assertNotIn("var", t.replace("/var/log", "").replace("/run", ""))

    def test_values_that_could_inject_lines_are_rejected(self):
        bad = [
            config.Config(pool="/p\nincremental no"),
            config.Config(pool="relative/path"),
            config.Config(pool="/has space"),
            config.Config(snapshot_dir="a/b"),
            config.Config(subvolumes=["home\n  target /x"]),
            config.Config(subvolumes=[]),
            config.Config(retention=config.Retention(local="24h\nsnapshot_create always")),
            config.Config(retention=config.Retention(target="forever")),
            config.Config(retention=config.Retention(local="")),
        ]
        for c in bad:
            with self.assertRaises(errors.Failure, msg=repr(c)):
                render.render_btrbk(c, with_targets=True)

    def test_error_lists_every_problem(self):
        with self.assertRaises(errors.Failure) as cm:
            render.render_btrbk(config.Config(pool="x", snapshot_dir="a/b"), with_targets=False)
        self.assertIn("pool", str(cm.exception))
        self.assertIn("snapshot_dir", str(cm.exception))


class UdevTests(unittest.TestCase):
    def test_rule(self):
        t = render.render_udev_rules(cfg_with_target())
        rules = [l for l in t.splitlines() if l.startswith("ACTION")]
        self.assertEqual(rules, [
            'ACTION=="add", SUBSYSTEM=="block", ENV{ID_FS_TYPE}=="crypto_LUKS", '
            'ENV{ID_FS_UUID}=="%s", TAG+="systemd", ENV{SYSTEMD_WANTS}+="smartsnap-send.service"' % LUKS])

    def test_uuid_is_lowercased(self):
        self.assertNotIn(LUKS.upper(), render.render_udev_rules(cfg_with_target()))

    def test_one_rule_per_disk(self):
        c = config.Config(targets=[config.Target(LUKS, BTRFS, "a"), config.Target("11111111-2222-3333-4444-555555555555", BTRFS, "b")])
        self.assertEqual(len([l for l in render.render_udev_rules(c).splitlines() if l.startswith("ACTION")]), 2)

    def test_no_disk_no_rule(self):
        t = render.render_udev_rules(config.Config())
        self.assertFalse([l for l in t.splitlines() if l.startswith("ACTION")])
        self.assertIn("No backup disk", t)

    def test_bad_uuid_or_name_rejected(self):
        for t in (config.Target('x"', BTRFS, "a"), config.Target(LUKS, "nope", "a"), config.Target(LUKS, BTRFS, "a\nACTION==x")):
            with self.assertRaises(errors.Failure):
                render.render_udev_rules(config.Config(targets=[t]))


class UnitTests(unittest.TestCase):
    def parse(self, text):
        p = configparser.ConfigParser(strict=False, interpolation=None)
        p.optionxform = str
        p.read_string(text)
        return p

    def test_names(self):
        self.assertEqual(sorted(render.render_units()), [
            "smartsnap-check.service", "smartsnap-check.timer", "smartsnap-notify@.service",
            "smartsnap-send.service", "smartsnap-snapshot.service", "smartsnap-snapshot.timer"])

    def test_services(self):
        for name, text in render.render_units().items():
            if not name.endswith(".service"):
                continue
            p = self.parse(text)
            self.assertEqual(p["Service"]["Type"], "oneshot", name)
            exe = p["Service"]["ExecStart"]
            self.assertTrue(exe.startswith(render.INSTALL_BIN + " "), name)
            self.assertFalse(set(exe) & set("|&;<>$`"), name)  # no shell syntax: systemd does not use a shell
            if name != "smartsnap-notify@.service":
                self.assertEqual(p["Unit"]["OnFailure"], "smartsnap-notify@%n.service", name)

    def test_notify_does_not_notify_about_itself(self):
        self.assertNotIn("OnFailure", render.render_units()["smartsnap-notify@.service"])

    def test_timers(self):
        u = render.render_units()
        p = self.parse(u["smartsnap-snapshot.timer"])
        self.assertEqual((p["Timer"]["OnCalendar"], p["Timer"]["Persistent"]), ("hourly", "true"))
        p = self.parse(u["smartsnap-check.timer"])
        self.assertEqual(p["Timer"]["OnCalendar"], "daily")
        for name in ("smartsnap-snapshot.timer", "smartsnap-check.timer"):
            self.assertEqual(self.parse(u[name])["Install"]["WantedBy"], "timers.target")

    def test_send_unit_is_started_only_by_udev(self):
        text = render.render_units()["smartsnap-send.service"]
        self.assertNotIn("[Install]\n", text)  # the only mention is the comment, which has no newline after it
        self.assertEqual(self.parse(text)["Service"]["TimeoutStartSec"], "infinity")

    def test_ends_with_newline(self):
        for name, text in render.render_units().items():
            self.assertTrue(text.endswith("\n") and not text.endswith("\n\n"), name)


class RenderAllTests(unittest.TestCase):
    def test_paths(self):
        files = render.render_all(cfg_with_target())
        self.assertEqual(sorted(files), sorted([
            "/etc/smartsnap/btrbk-local.conf", "/etc/smartsnap/btrbk-send.conf",
            "/etc/udev/rules.d/90-smartsnap.rules",
            "/etc/systemd/system/smartsnap-check.service", "/etc/systemd/system/smartsnap-check.timer",
            "/etc/systemd/system/smartsnap-notify@.service", "/etc/systemd/system/smartsnap-send.service",
            "/etc/systemd/system/smartsnap-snapshot.service", "/etc/systemd/system/smartsnap-snapshot.timer"]))

    def test_deterministic(self):
        self.assertEqual(render.render_all(config.Config()), render.render_all(config.Config()))

    def test_invalid_config_renders_nothing(self):
        with self.assertRaises(errors.Failure):
            render.render_all(config.Config(pool="bad"))


class UnchangedBundleTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = os.path.join(self._tmp.name, ".smartsnap", "capture")

    def tearDown(self):
        self._tmp.cleanup()

    def bundle(self, created="t1", **files):
        import json
        import hashlib
        files = {k: v for k, v in files.items()}
        manifest = {"format": 1, "created": created, "warnings": [],
                    "files": {n: {"size": len(b), "sha256": hashlib.sha256(b).hexdigest()} for n, b in files.items()}}
        files["manifest.json"] = (json.dumps(manifest) + "\n").encode()
        return capture.Bundle(files, [])

    def inode(self, name):
        return os.stat(os.path.join(self.dir, name)).st_ino

    def test_identical_content_is_not_rewritten(self):
        self.assertTrue(capture.write_bundle(self.bundle(a=b"1", b=b"2"), self.dir))
        before = (self.inode("a"), self.inode("manifest.json"))
        self.assertFalse(capture.write_bundle(self.bundle(created="t2", a=b"1", b=b"2"), self.dir))  # only the timestamp differs
        self.assertEqual((self.inode("a"), self.inode("manifest.json")), before)

    def test_changed_content_is_written(self):
        capture.write_bundle(self.bundle(a=b"1"), self.dir)
        self.assertTrue(capture.write_bundle(self.bundle(a=b"2"), self.dir))
        with open(os.path.join(self.dir, "a"), "rb") as fh:
            self.assertEqual(fh.read(), b"2")

    def test_added_file_is_written(self):
        capture.write_bundle(self.bundle(a=b"1"), self.dir)
        self.assertTrue(capture.write_bundle(self.bundle(a=b"1", b=b"2"), self.dir))

    def test_damaged_bundle_is_rewritten(self):
        capture.write_bundle(self.bundle(a=b"1"), self.dir)
        os.remove(os.path.join(self.dir, "a"))
        self.assertTrue(capture.write_bundle(self.bundle(a=b"1"), self.dir))
        self.assertTrue(os.path.exists(os.path.join(self.dir, "a")))

    def test_truncated_file_is_rewritten(self):
        capture.write_bundle(self.bundle(a=b"12345"), self.dir)
        with open(os.path.join(self.dir, "a"), "wb") as fh:
            fh.write(b"1")
        self.assertTrue(capture.write_bundle(self.bundle(a=b"12345"), self.dir))

    def test_unreadable_manifest_means_write(self):
        capture.write_bundle(self.bundle(a=b"1"), self.dir)
        with open(os.path.join(self.dir, "manifest.json"), "w") as fh:
            fh.write("not json")
        self.assertTrue(capture.write_bundle(self.bundle(a=b"1"), self.dir))

    def test_dry_run_reports_would_write(self):
        self.assertTrue(capture.write_bundle(self.bundle(a=b"1"), self.dir, dry_run=True))
        self.assertFalse(os.path.exists(self.dir))


if __name__ == "__main__":
    unittest.main()
