"""restore_etc.py: the decisions of 7.6 for `/etc` (spec 7.6, T-etc, E.7, E.20)."""
import io
import tarfile

import helpers
from smartsnap import restore_etc as etc
from smartsnap.parsers import ConfigDiffEntry, parse_config_diff

F = etc.EtcFile


def f(text, mode=0o644, uid=0, gid=0):
    return F("file", 0o100000 | mode, uid, gid, text.encode())


def d(mode=0o755):
    return F("dir", 0o040000 | mode, 0, 0, b"")


def diff(*entries):
    return [ConfigDiffEntry(flag, path) for flag, path in entries]


NM_OLD = """[connection]
id=HomeWifi
uuid=1111
type=wifi
timestamp=100

[wifi-security]
psk=old-secret

[ipv4]
dns=8.8.4.4;
method=auto
"""
NM_NEW = NM_OLD.replace("uuid=1111", "uuid=2222").replace("timestamp=100", "timestamp=200") \
    .replace("psk=old-secret", "psk=new-secret").replace("dns=8.8.4.4;\n", "")


class RecordedTests(helpers.TestCase):
    """7.6, measured on the base VM image: of the 34 recorded M/A entries outside the never-transferred groups, 27
    are in the fresh diff and 7 are not (the two NetworkManager profiles and the old btrbk files)."""

    def setUp(self):
        self.old = parse_config_diff(helpers.fixture("ostree-config-diff.txt"))
        self.fresh = parse_config_diff(helpers.fixture("fresh-config-diff.txt"))
        paths = [e.path for e in self.old if e.flag != "D"]
        # an entry with entries below it is a directory (E.7: directories are listed besides their files)
        self.files = {p: d() if any(q.startswith(p + "/") for q in paths) else f("old " + p) for p in paths}

    def test_never_transferred_groups_leave_34(self):
        plan = etc.decide(self.old, self.fresh, self.files, {})
        self.assertEqual(len(plan.items) + len(plan.directories), 34)
        self.assertEqual(sum(plan.never.values()), 104 - 1 - 34)
        self.assertEqual(plan.deleted, ["systemd/system/multi-user.target.wants/flatpak-add-fedora-repos.service"])

    def test_with_the_fresh_files_equal_only_the_seven_are_taken(self):
        fresh_files = {p: v for p, v in self.files.items() if p in {e.path for e in self.fresh}}
        plan = etc.decide(self.old, self.fresh, self.files, fresh_files)
        taken = sorted(i.path for i in plan.taken())
        self.assertEqual(taken, ["NetworkManager/system-connections/HomeWifi.nmconnection",
                                 "NetworkManager/system-connections/Wired connection 1.nmconnection",
                                 "btrbk/btrbk.conf", "systemd/system/btrbk.service", "systemd/system/btrbk.timer",
                                 "systemd/system/timers.target.wants/btrbk.timer"])
        self.assertIn("btrbk", plan.directories)  # the seventh: a directory, created when needed
        self.assertEqual([i.path for i in plan.items if i.action == etc.KEEP], [])

    def test_the_known_user_settings_are_taken_when_they_differ(self):
        fresh_files = {e.path: f("fresh") for e in self.fresh if e.path in self.files and self.files[e.path].kind == "file"}
        plan = etc.decide(self.old, self.fresh, self.files, fresh_files)
        known = {i.path for i in plan.taken()} & etc.KNOWN_USER_SETTINGS
        self.assertEqual(known, {"locale.conf", "vconsole.conf", "X11/xorg.conf.d/00-keyboard.conf"})
        keep = {i.path for i in plan.items if i.action == etc.KEEP}
        self.assertIn("localtime", keep)  # deliberately not a known setting (7.6)
        self.assertIn("udev/hwdb.bin", keep)  # generated, and present on the fresh system


class RowTests(helpers.TestCase):
    """T-etc: one file for every row of the 7.6 tables."""

    def plan(self, old_diff, fresh_diff, old_files, fresh_files, **kw):
        plan = etc.decide(diff(*old_diff), diff(*fresh_diff), old_files, fresh_files, **kw)
        return {i.path: i for i in plan.items}, plan

    def test_every_row(self):
        items, plan = self.plan(
            [("M", "fstab"), ("A", "sudoers.d/90-pedro"), ("M", "chrony.conf"), ("M", "tuned/active_profile"),
             ("M", "locale.conf"), ("A", "NetworkManager/system-connections/HomeWifi.nmconnection"), ("D", "x.service")],
            [("M", "chrony.conf"), ("M", "tuned/active_profile"), ("M", "locale.conf"),
             ("A", "NetworkManager/system-connections/HomeWifi.nmconnection")],
            {"fstab": f("old"), "sudoers.d/90-pedro": f("pedro ALL=(ALL) ALL\n", 0o440), "chrony.conf": f("server a\n"),
             "tuned/active_profile": f("balanced\n"), "locale.conf": f("LANG=de_DE.UTF-8\n"),
             "NetworkManager/system-connections/HomeWifi.nmconnection": f(NM_OLD, 0o600)},
            {"chrony.conf": f("server a\n"), "tuned/active_profile": f("powersave\n"), "locale.conf": f("LANG=en_US.UTF-8\n"),
             "NetworkManager/system-connections/HomeWifi.nmconnection": f(NM_NEW, 0o600)})
        self.assertEqual(plan.never, {"install- or machine-bound": 1})
        self.assertNotIn("fstab", items)
        self.assertEqual((items["sudoers.d/90-pedro"].action, items["sudoers.d/90-pedro"].reason),
                         (etc.TAKE, "only the old system changed it"))
        self.assertEqual(items["chrony.conf"].action, etc.SKIP)
        self.assertEqual(items["tuned/active_profile"].action, etc.KEEP)
        self.assertEqual(items["tuned/active_profile"].differences, ["2 differing lines"])
        self.assertEqual(items["locale.conf"].action, etc.TAKE)
        nm = items["NetworkManager/system-connections/HomeWifi.nmconnection"]
        self.assertEqual(nm.action, etc.KEEP)
        self.assertEqual(nm.differences, ["ipv4.dns: 8.8.4.4; → (not set)", "wifi-security.psk: <hidden> → <hidden>"])
        self.assertEqual(plan.deleted, ["x.service"])

    def test_smartsnaps_own_files_are_left_to_install_but_its_config_is_taken(self):
        """7.6: the generated files of 4.1 start a binary and need a key that only step C4 brings."""
        own = ["smartsnap/btrbk.conf", "smartsnap/btrbk-send.conf", "systemd/system/smartsnap-send.service",
               "systemd/system/smartsnap-notify@.service", "systemd/system/timers.target.wants/smartsnap-send.timer",
               "udev/rules.d/90-smartsnap.rules",
               "xdg/autostart/smartsnap-restore.desktop"]  # a capture taken while a restore runs (E.21)
        items, plan = self.plan([("A", p) for p in own + ["smartsnap/config.toml"]], [],
                                {p: f("x") for p in own + ["smartsnap/config.toml"]}, {})
        self.assertEqual(plan.never, {"smartsnap's own generated files": len(own)})
        self.assertEqual(list(items), ["smartsnap/config.toml"])
        self.assertEqual(items["smartsnap/config.toml"].action, etc.TAKE)

    def test_a_profile_that_differs_only_in_uuid_and_timestamp_is_equal(self):
        same = NM_OLD.replace("uuid=1111", "uuid=3333").replace("timestamp=100", "timestamp=300")
        p = "NetworkManager/system-connections/HomeWifi.nmconnection"
        items, _ = self.plan([("A", p)], [("A", p)], {p: f(NM_OLD, 0o600)}, {p: f(same, 0o600)})
        self.assertEqual(items[p].action, etc.SKIP)

    def test_a_mode_change_is_a_difference(self):
        items, _ = self.plan([("M", "a.conf")], [("M", "a.conf")], {"a.conf": f("x", 0o600)}, {"a.conf": f("x", 0o644)})
        self.assertEqual((items["a.conf"].action, items["a.conf"].differences), (etc.KEEP, ["mode: 600 → 644"]))

    def test_unit_files_show_their_keys(self):
        old, new = "[Timer]\nOnCalendar=daily\n", "[Timer]\nOnCalendar=hourly\nPersistent=true\n"
        self.assertEqual(etc.differences("systemd/system/x.timer", f(old), f(new)),
                         ["Timer.OnCalendar: daily → hourly", "Timer.Persistent: (not set) → true"])

    def test_every_file_can_be_switched(self):
        items, _ = self.plan([("A", "a"), ("M", "b"), ("M", "c")], [("M", "b"), ("M", "c")],
                             {"a": f("1"), "b": f("2"), "c": f("3")}, {"b": f("x"), "c": f("3")},
                             switches={"a": etc.KEEP, "b": etc.TAKE, "c": etc.TAKE})
        self.assertEqual([(items[p].default, items[p].action) for p in "abc"],
                         [(etc.TAKE, etc.KEEP), (etc.KEEP, etc.TAKE), (etc.SKIP, etc.TAKE)])

    def test_a_newer_image_flags_modified_files_over_its_defaults(self):
        items, _ = self.plan([("M", "a.conf"), ("A", "b.conf"), ("M", "c.conf")], [],
                             {"a.conf": f("1"), "b.conf": f("2"), "c.conf": f("3")}, {},
                             newer_image=True, image_defaults={"a.conf", "b.conf"})
        self.assertEqual([items[p].overrides_default for p in ("a.conf", "b.conf", "c.conf")], [True, False, False])
        items, _ = self.plan([("M", "a.conf")], [], {"a.conf": f("1")}, {}, image_defaults={"a.conf"})
        self.assertFalse(items["a.conf"].overrides_default)  # equal versions: no flag

    def test_a_directory_is_one_item_with_the_files_below_it(self):
        items, plan = self.plan([("A", "foo"), ("A", "foo/a.conf"), ("A", "foo/sub"), ("A", "foo/sub/b.conf")], [],
                                {"foo": d(), "foo/a.conf": f("a"), "foo/sub": d(), "foo/sub/b.conf": f("b")}, {})
        self.assertEqual(plan.directories, ["foo", "foo/sub"])
        self.assertEqual([items[p].directory for p in ("foo/a.conf", "foo/sub/b.conf")], ["foo", "foo"])

    def test_an_entry_that_etc_tar_does_not_hold_is_listed(self):
        _, plan = self.plan([("A", "gone.conf")], [], {}, {})
        self.assertEqual((plan.items, plan.missing), ([], ["gone.conf"]))


class TarTests(helpers.TestCase):
    def test_files_directories_and_symlinks_are_read_by_path(self):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as tar:
            for name, kind, data in (("etc/a", tarfile.DIRTYPE, b""), ("etc/a/b.conf", tarfile.REGTYPE, b"x=1\n"),
                                     ("etc/l", tarfile.SYMTYPE, b""), ("etc/skip", tarfile.REGTYPE, b"no")):
                info = tarfile.TarInfo(name)
                info.type, info.mode, info.uid, info.gid = kind, 0o640, 0, 10
                if kind == tarfile.SYMTYPE:
                    info.linkname = "../usr/x"
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data) if data else None)
        buf.seek(0)
        got = etc.read_tar(buf, {"a", "a/b.conf", "l"})
        self.assertEqual(got, {"a": F("dir", 0o640, 0, 10, b""), "a/b.conf": F("file", 0o640, 0, 10, b"x=1\n"),
                               "l": F("symlink", 0o640, 0, 10, b"../usr/x")})
