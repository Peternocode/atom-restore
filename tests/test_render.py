import configparser
import unittest

import helpers  # noqa: F401 (puts src/ on sys.path)
from smartsnap import config, errors, render

LUKS = "b9b80d18-072c-45b0-b7c7-df942d5f3c1b"
BTRFS = "fb6940c7-716a-4e33-8975-a1384c9c7ae1"


def cfg_with_target(**over):
    c = config.Config(targets=[config.Target(LUKS.upper(), BTRFS, "disk-a")])
    for k, v in over.items():
        setattr(c, k, v)
    return c


def sections(text):
    """[(subvolume, {option: value}, target)] of a rendered btrbk.conf, and the global options."""
    found, glob = [], {}
    for line in text.splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        words = line.split(None, 1)
        if line.startswith("  subvolume "):
            found.append([words[1], {}, None])
        elif line.startswith("    target "):
            found[-1][2] = words[1]
        elif line.startswith("    "):
            found[-1][1][words[0]] = words[1].strip()
        elif not line.startswith(" "):
            glob[words[0]] = words[1].strip()
    return [tuple(f) for f in found], glob


class BtrbkConfigTests(helpers.TestCase):
    """spec 5.3: a mirror and a savepoint section per subvolume, both sent to the disk."""

    def test_the_mirror_keeps_the_newest_here_and_target_keep_days_on_the_disk(self):
        found, _ = sections(render.render_btrbk(config.Config()))
        mirror = [f for f in found if f[1]["group"] == "mirror"]
        self.assertEqual([(sv, target) for sv, _, target in mirror],
                         [("home", "/run/atom-restore/target/bazzite_home"), ("var", "/run/atom-restore/target/bazzite_var")])
        for _, opts, _ in mirror:
            self.assertEqual(opts, {"group": "mirror", "snapshot_create": "always", "snapshot_preserve_min": "latest",
                                    "snapshot_preserve": "no", "target_preserve_min": "latest", "target_preserve": "1d"})

    def test_savepoints_have_their_own_name_and_are_kept_until_removed(self):
        found, _ = sections(render.render_btrbk(config.Config()))
        saves = [f for f in found if f[1]["group"] == "savepoint"]
        self.assertEqual([(sv, opts["snapshot_name"], target) for sv, opts, target in saves], [
            ("home", "home-savepoint", "/run/atom-restore/target/bazzite_home"),
            ("var", "var-savepoint", "/run/atom-restore/target/bazzite_var")])
        for _, opts, _ in saves:
            self.assertEqual((opts["snapshot_preserve_min"], opts["target_preserve_min"]), ("all", "all"))
            self.assertNotIn("snapshot_preserve", opts)

    def test_the_global_part_is_shared_by_both(self):
        _, glob = sections(render.render_btrbk(config.Config()))
        self.assertEqual(glob, {"transaction_log": "/var/log/btrbk.log", "lockfile": "/run/lock/btrbk.lock",
                                "timestamp_format": "long", "incremental": "yes", "volume": "/var/mnt/btr_pool"})

    def test_target_keep_latest_keeps_only_the_newest(self):
        found, _ = sections(render.render_btrbk(config.Config(mirror=config.Mirror(target_keep="latest"))))
        self.assertEqual({f[1]["target_preserve"] for f in found if f[1]["group"] == "mirror"}, {"no"})

    def test_custom_values(self):
        c = config.Config(pool="/mnt/pool", snapshot_dir="snaps", subvolumes=["home"],
                          mirror=config.Mirror(target_keep="7d 4w"))
        t = render.render_btrbk(c)
        for expected in ("volume /mnt/pool", "snapshot_dir snaps", "target_preserve         7d 4w",
                         "target /run/atom-restore/target/bazzite_home"):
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
            config.Config(mirror=config.Mirror(target_keep="2d\nsnapshot_create no")),
            config.Config(mirror=config.Mirror(target_keep="forever")),
            config.Config(mirror=config.Mirror(target_keep="")),
        ]
        for c in bad:
            with self.assertRaises(errors.Failure, msg=repr(c)):
                render.render_btrbk(c)

    def test_error_lists_every_problem(self):
        with self.assertRaises(errors.Failure) as cm:
            render.render_btrbk(config.Config(pool="x", snapshot_dir="a/b"))
        self.assertIn("pool", str(cm.exception))
        self.assertIn("snapshot_dir", str(cm.exception))


class UdevTests(helpers.TestCase):
    def test_rule(self):
        t = render.render_udev_rules(cfg_with_target())
        rules = [l for l in t.splitlines() if l.startswith("ACTION")]
        self.assertEqual(rules, [
            'ACTION=="add", SUBSYSTEM=="block", ENV{ID_FS_TYPE}=="crypto_LUKS", '
            'ENV{ID_FS_UUID}=="%s", TAG+="systemd", ENV{SYSTEMD_WANTS}+="atom-restore-send.service"' % LUKS])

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


class UnitTests(helpers.TestCase):
    def parse(self, text):
        p = configparser.ConfigParser(strict=False, interpolation=None)
        p.optionxform = str
        p.read_string(text)
        return p

    def test_names(self):
        self.assertEqual(sorted(render.render_units(config.Config())), [
            "atom-restore-check.service", "atom-restore-check.timer", "atom-restore-notify@.service",
            "atom-restore-send.service", "atom-restore-send.timer"])

    def test_services(self):
        for name, text in render.render_units(config.Config()).items():
            if not name.endswith(".service"):
                continue
            p = self.parse(text)
            self.assertEqual(p["Service"]["Type"], "oneshot", name)
            exe = p["Service"]["ExecStart"]
            self.assertTrue(exe.startswith(render.INSTALL_BIN + " "), name)
            self.assertFalse(set(exe) & set("|&;<>$`"), name)  # no shell syntax: systemd does not use a shell
            if name != "atom-restore-notify@.service":
                self.assertEqual(p["Unit"]["OnFailure"], "atom-restore-notify@%n.service", name)

    def test_notify_does_not_notify_about_itself(self):
        self.assertNotIn("OnFailure", render.render_units(config.Config())["atom-restore-notify@.service"])

    def test_timers(self):
        u = render.render_units(config.Config())
        p = self.parse(u["atom-restore-send.timer"])
        self.assertEqual((p["Timer"]["OnCalendar"], p["Timer"]["Persistent"]), ("daily", "true"))  # send_every, 5.1
        p = self.parse(u["atom-restore-check.timer"])
        self.assertEqual(p["Timer"]["OnCalendar"], "daily")
        for name in ("atom-restore-send.timer", "atom-restore-check.timer"):
            self.assertEqual(self.parse(u[name])["Install"]["WantedBy"], "timers.target")

    def test_send_every_is_the_calendar_of_the_send_timer(self):
        u = render.render_units(config.Config(mirror=config.Mirror(send_every="*-*-* 12:00:00")))
        self.assertEqual(self.parse(u["atom-restore-send.timer"])["Timer"]["OnCalendar"], "*-*-* 12:00:00")

    def test_send_unit_is_started_by_udev_and_its_timer_and_says_if_connected(self):
        text = render.render_units(config.Config())["atom-restore-send.service"]
        self.assertNotIn("[Install]\n", text)  # the only mention is the comment, which has no newline after it
        service = self.parse(text)["Service"]
        self.assertEqual(service["TimeoutStartSec"], "infinity")
        self.assertEqual(service["ExecStart"], "/usr/local/bin/atom-restore send --if-connected")  # 5.5

    def test_ends_with_newline(self):
        for name, text in render.render_units(config.Config()).items():
            self.assertTrue(text.endswith("\n") and not text.endswith("\n\n"), name)


class RenderAllTests(helpers.TestCase):
    def test_paths(self):
        files = render.render_all(cfg_with_target())
        self.assertEqual(sorted(files), sorted([
            "/etc/atom-restore/btrbk.conf", "/etc/udev/rules.d/90-atom-restore.rules",
            "/etc/systemd/system/atom-restore-check.service", "/etc/systemd/system/atom-restore-check.timer",
            "/etc/systemd/system/atom-restore-notify@.service", "/etc/systemd/system/atom-restore-send.service",
            "/etc/systemd/system/atom-restore-send.timer"]))

    def test_the_files_of_the_archive_model_are_not_written(self):
        files = render.render_all(config.Config())
        for path in render.OBSOLETE_FILES:
            self.assertNotIn(path, files)

    def test_deterministic(self):
        self.assertEqual(render.render_all(config.Config()), render.render_all(config.Config()))

    def test_invalid_config_renders_nothing(self):
        with self.assertRaises(errors.Failure):
            render.render_all(config.Config(pool="bad"))


if __name__ == "__main__":
    unittest.main()


class UnitsAtBootTests(helpers.TestCase):
    def test_no_unit_is_below_var(self):
        # systemd reads the units before /var is mounted, and /usr/local is /var/usrlocal (E.8)
        for path in render.render_all(cfg_with_target()):
            self.assertFalse(path.startswith(("/usr/local/", "/var/")), path)

    def test_the_send_service_does_not_start_while_the_hold_is_there(self):
        unit = render.render_units(cfg_with_target())["atom-restore-send.service"]
        self.assertIn("\nConditionPathExists=!/run/atom-restore.hands-off\n", unit.split("[Service]")[0])
        self.assertEqual((render.HANDS_OFF, render.HANDS_ON),
                         ("sudo touch /run/atom-restore.hands-off", "sudo rm /run/atom-restore.hands-off"))
