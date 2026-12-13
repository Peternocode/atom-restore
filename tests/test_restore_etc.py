"""restore_etc.py: the decisions of 7.6 for `/etc` (spec 7.6, T-etc, E.7, E.20)."""
import hashlib
import io
import json
import os
import tarfile

import fuzz
import helpers
from fresh_system import POOL_LINE, Fresh, RestoreWorld

from smartsnap import errors
from smartsnap import restore_etc as etc
from smartsnap.parsers import ConfigDiffEntry, parse_config_diff

POOL = helpers.POOL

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


# The rules of `etc` added by the observation of installations (E.20, E.23) that the recorded diff has entries of
OBSERVED_RULES = ("udev/hwdb.bin", "dconf/db/distro", "cups/subscriptions.conf", "cups/subscriptions.conf.O")


class RecordedTests(helpers.TestCase):
    """7.6 on the recorded diffs: of the 34 recorded M/A entries outside the groups of 7.6 before M13, the four of
    the rules found by the observation (E.20) leave 30; 7 of them are not in the fresh diff (the two NetworkManager
    profiles and the old btrbk files)."""

    def setUp(self):
        self.old = parse_config_diff(helpers.fixture("ostree-config-diff.txt"))
        self.fresh = parse_config_diff(helpers.fixture("fresh-config-diff.txt"))
        paths = [e.path for e in self.old if e.flag != "D"]
        # an entry with entries below it is a directory (E.7: directories are listed besides their files)
        self.files = {p: d() if any(q.startswith(p + "/") for q in paths) else f("old " + p) for p in paths}

    def test_the_rules_leave_30(self):
        plan = etc.decide(self.old, self.files, {})
        self.assertEqual(len(plan.items) + len(plan.directories), 34 - len(OBSERVED_RULES))
        self.assertEqual(sum(plan.never.values()), 104 - 1 - 34 + len(OBSERVED_RULES))
        self.assertEqual(plan.deleted, ["systemd/system/multi-user.target.wants/flatpak-add-fedora-repos.service"])

    def test_the_identity_is_taken_when_it_is_kept(self):
        """machine-id and hostname are in the recorded diff; the ssh host keys are not (E.20, T-etc-fresh)."""
        other = etc.decide(self.old, self.files, {})
        same = etc.decide(self.old, self.files, {}, same_machine=True)
        self.assertEqual(sorted({i.path for i in same.items} - {i.path for i in other.items}), ["hostname", "machine-id"])
        self.assertEqual(other.never["the identity of the computer"], 2)
        self.assertNotIn("the identity of the computer", same.never)

    def test_with_the_fresh_files_equal_only_the_seven_are_taken(self):
        fresh_files = {p: v for p, v in self.files.items() if p in {e.path for e in self.fresh}}
        plan = etc.decide(self.old, self.files, fresh_files)
        taken = sorted(i.path for i in plan.taken())
        self.assertEqual(taken, ["NetworkManager/system-connections/HomeWifi.nmconnection",
                                 "NetworkManager/system-connections/Wired connection 1.nmconnection",
                                 "btrbk/btrbk.conf", "systemd/system/btrbk.service", "systemd/system/btrbk.timer",
                                 "systemd/system/timers.target.wants/btrbk.timer"])
        self.assertIn("btrbk", plan.directories)  # the seventh: a directory, created when needed
        self.assertEqual({i.action for i in plan.items} - {etc.TAKE}, {etc.SKIP})

    def test_a_file_both_systems_wrote_stays_the_fresh_one(self):
        """The rule `written by both systems` (ADR-0065): every entry of both diffs that differs is kept, the
        choices of the installer among them; what only the old system changed is taken."""
        fresh_files = {e.path: f("fresh") for e in self.fresh if e.path in self.files and self.files[e.path].kind == "file"}
        plan = etc.decide(self.old, self.files, fresh_files, fresh_diff=self.fresh)
        kept = {i.path for i in plan.items if i.action == etc.KEEP}
        self.assertLessEqual({"localtime", "locale.conf", "vconsole.conf", "X11/xorg.conf.d/00-keyboard.conf"}, kept)
        self.assertEqual({i.reason for i in plan.items if i.action == etc.KEEP}, {etc.BOTH_WRITTEN})
        self.assertEqual(sorted(i.path for i in plan.taken()),
                         ["NetworkManager/system-connections/HomeWifi.nmconnection",
                          "NetworkManager/system-connections/Wired connection 1.nmconnection",
                          "btrbk/btrbk.conf", "systemd/system/btrbk.service", "systemd/system/btrbk.timer",
                          "systemd/system/timers.target.wants/btrbk.timer"])


class KinoiteTests(helpers.TestCase):
    """M9: the fresh /etc of Fedora Kinoite 44 (94 entries). Restored onto a fresh installation of the same image
    whose files are the same, nothing is taken: what the installer writes the same way is skipped, so a list of the
    image's own files is not needed."""

    def test_a_fresh_kinoite_onto_the_same_fresh_kinoite_takes_nothing(self):
        diff_ = parse_config_diff(helpers.fixture("kinoite-config-diff.txt"))
        paths = [e.path for e in diff_ if e.flag != "D"]
        files = {p: d() if any(q.startswith(p + "/") for q in paths) else f("old " + p) for p in paths}
        plan = etc.decide(diff_, files, dict(files))
        self.assertEqual(plan.taken(), [])
        self.assertIn("systemd/system.control/user-968.slice.d", {p for p in paths if etc.never_group(p)})
        self.assertNotIn("bazzite", paths)  # the image bookkeeping of 7.6 is Bazzite's own


class RowTests(helpers.TestCase):
    """T-etc: one file for every case of 7.6."""

    def plan(self, old_diff, old_files, fresh_files, fresh_diff=(), **kw):
        plan = etc.decide(diff(*old_diff), old_files, fresh_files, fresh_diff=diff(*fresh_diff), **kw)
        return {i.path: i for i in plan.items}, plan

    def test_every_case(self):
        items, plan = self.plan(
            [("M", "fstab"), ("A", "sudoers.d/90-pedro"), ("M", "chrony.conf"), ("M", "tuned/active_profile"),
             ("M", "locale.conf"), ("A", "NetworkManager/system-connections/HomeWifi.nmconnection"), ("D", "x.service"),
             ("M", "hostname")],
            {"fstab": f("old"), "sudoers.d/90-pedro": f("pedro ALL=(ALL) ALL\n", 0o440), "chrony.conf": f("server a\n"),
             "tuned/active_profile": f("balanced\n"), "locale.conf": f("LANG=de_DE.UTF-8\n"),
             "NetworkManager/system-connections/HomeWifi.nmconnection": f(NM_OLD, 0o600), "hostname": f("old\n")},
            {"chrony.conf": f("server a\n"), "tuned/active_profile": f("powersave\n"), "locale.conf": f("LANG=en_US.UTF-8\n"),
             "NetworkManager/system-connections/HomeWifi.nmconnection": f(NM_NEW, 0o600), "hostname": f("new\n")},
            [("M", "chrony.conf"), ("M", "tuned/active_profile"), ("M", "locale.conf"), ("M", "hostname"),
             ("A", "NetworkManager/system-connections/HomeWifi.nmconnection")])
        self.assertEqual(plan.never, {"install- or machine-bound": 1, "the identity of the computer": 1})
        self.assertNotIn("fstab", items)
        self.assertEqual((items["sudoers.d/90-pedro"].action, items["sudoers.d/90-pedro"].reason),
                         (etc.TAKE, "the old system changed it"))
        self.assertEqual(items["chrony.conf"].action, etc.SKIP)
        self.assertEqual((items["tuned/active_profile"].action, items["tuned/active_profile"].reason),
                         (etc.KEEP, "written by both systems; this system's is kept"))
        self.assertEqual(items["tuned/active_profile"].differences, ["2 differing lines"])
        self.assertEqual(items["locale.conf"].action, etc.KEEP)
        nm = items["NetworkManager/system-connections/HomeWifi.nmconnection"]
        self.assertEqual(nm.action, etc.KEEP)  # the DNS of the old profile: shown, one switch takes it
        self.assertEqual(nm.differences, ["connection.timestamp: 100 → 200", "connection.uuid: 1111 → 2222",
                                          "ipv4.dns: 8.8.4.4; → (not set)", "wifi-security.psk: <hidden> → <hidden>"])
        self.assertEqual(plan.deleted, ["x.service"])

    def test_atom_restores_own_files_are_left_to_install_but_its_config_is_taken(self):
        """7.6: the generated files of 4.1 start a binary and need a key that only step C4 brings."""
        own = ["atom-restore/btrbk.conf", "atom-restore/btrbk-send.conf", "systemd/system/atom-restore-send.service",
               "systemd/system/atom-restore-notify@.service", "systemd/system/timers.target.wants/atom-restore-send.timer",
               "udev/rules.d/90-atom-restore.rules",
               "xdg/autostart/atom-restore-restore.desktop"]  # a capture taken while a restore runs (E.21)
        items, plan = self.plan([("A", p) for p in own + ["atom-restore/config.toml"]],
                                {p: f("x") for p in own + ["atom-restore/config.toml"]}, {})
        self.assertEqual(plan.never, {"atom-restore's own generated files": len(own)})
        self.assertEqual(list(items), ["atom-restore/config.toml"])
        self.assertEqual(items["atom-restore/config.toml"].action, etc.TAKE)

    def test_a_profile_that_differs_only_in_uuid_and_timestamp_is_the_backups(self):
        """Model A: the backup's profile, its id with it (the comparison that ignored them is gone, ADR-0064)."""
        same = NM_OLD.replace("uuid=1111", "uuid=3333").replace("timestamp=100", "timestamp=300")
        p = "NetworkManager/system-connections/HomeWifi.nmconnection"
        items, _ = self.plan([("A", p)], {p: f(NM_OLD, 0o600)}, {p: f(same, 0o600)})
        self.assertEqual((items[p].action, items[p].differences),
                         (etc.TAKE, ["connection.timestamp: 100 → 300", "connection.uuid: 1111 → 3333"]))

    def test_a_mode_change_is_a_difference(self):
        items, _ = self.plan([("M", "a.conf")], {"a.conf": f("x", 0o600)}, {"a.conf": f("x", 0o644)})
        self.assertEqual((items["a.conf"].action, items["a.conf"].differences), (etc.TAKE, ["mode: 600 → 644"]))

    def test_unit_files_show_their_keys(self):
        old, new = "[Timer]\nOnCalendar=daily\n", "[Timer]\nOnCalendar=hourly\nPersistent=true\n"
        self.assertEqual(etc.differences("systemd/system/x.timer", f(old), f(new)),
                         ["Timer.OnCalendar: daily → hourly", "Timer.Persistent: (not set) → true"])

    def test_every_file_can_be_switched(self):
        items, _ = self.plan([("A", "a"), ("M", "b"), ("M", "c")], {"a": f("1"), "b": f("2"), "c": f("3")},
                             {"b": f("x"), "c": f("3")}, switches={"a": etc.KEEP, "b": etc.KEEP, "c": etc.TAKE})
        self.assertEqual([(items[p].default, items[p].action) for p in "abc"],
                         [(etc.TAKE, etc.KEEP), (etc.TAKE, etc.KEEP), (etc.SKIP, etc.TAKE)])

    def test_a_newer_image_flags_modified_files_over_its_defaults(self):
        items, _ = self.plan([("M", "a.conf"), ("A", "b.conf"), ("M", "c.conf")],
                             {"a.conf": f("1"), "b.conf": f("2"), "c.conf": f("3")}, {},
                             newer_image=True, image_defaults={"a.conf", "b.conf"})
        self.assertEqual([items[p].overrides_default for p in ("a.conf", "b.conf", "c.conf")], [True, False, False])
        items, _ = self.plan([("M", "a.conf")], {"a.conf": f("1")}, {}, image_defaults={"a.conf"})
        self.assertFalse(items["a.conf"].overrides_default)  # equal versions: no flag

    def test_a_directory_is_one_item_with_the_files_below_it(self):
        items, plan = self.plan([("A", "foo"), ("A", "foo/a.conf"), ("A", "foo/sub"), ("A", "foo/sub/b.conf")],
                                {"foo": d(), "foo/a.conf": f("a"), "foo/sub": d(), "foo/sub/b.conf": f("b")}, {})
        self.assertEqual(plan.directories, ["foo", "foo/sub"])
        self.assertEqual([items[p].directory for p in ("foo/a.conf", "foo/sub/b.conf")], ["foo", "foo"])

    def test_a_deletion_of_the_old_system_is_kept_here_unless_switched(self):
        """ADR-0062, E.20: a `D` entry is shown and not carried out by default; the person can switch it."""
        items, plan = self.plan([("D", "fuse.conf"), ("D", "gone.conf"), ("D", "fstab")], {},
                                {"fuse.conf": f("x"), "fstab": f("y")})
        self.assertEqual((items["fuse.conf"].action, items["fuse.conf"].deleted), (etc.KEEP, True))
        self.assertEqual(plan.deleted, ["gone.conf", "fstab"])  # not here either; a rule
        self.assertIn(items["fuse.conf"], etc.choices(plan))
        lines = etc.format_plan(plan)
        self.assertIn("1 keep  fuse.conf: deleted on the old system; this system has it", lines)
        self.assertTrue(any(line.startswith("a file deleted on the old system may be one the new image needs") for line in lines))
        items, plan = self.plan([("D", "fuse.conf")], {}, {"fuse.conf": f("x")}, switches={"fuse.conf": etc.TAKE})
        self.assertIn("1 delete  fuse.conf: deleted on the old system; this system has it (switched)", etc.format_plan(plan))
        self.assertEqual(plan.written(), [])

    def test_an_entry_that_etc_tar_does_not_hold_is_listed(self):
        _, plan = self.plan([("A", "gone.conf")], {}, {})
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


# --- B6 through the command (7.6, T-etc), on the fresh system of fresh_system.Fresh ----------

class EtcTests(RestoreWorld):
    """B6 through the command (7.6, E.21): the fresh reference, the plan, the switches, the files, the resume."""
    FRESH_DIFF = "M    locale.conf\nM    chrony.conf\n"
    OLD = {"sudoers.d": None, "sudoers.d/90-tester": "tester ALL=(ALL) ALL\n", "locale.conf": "LANG=de_DE.UTF-8\n",
           "chrony.conf": "server old.example\n", "foo": None, "foo/a.conf": "a=1\n", "fstab": "old fstab\n"}
    OLD_DIFF = "".join("%s    %s\n" % ("M" if p in ("locale.conf", "chrony.conf", "fstab") else "A", p) for p in sorted(OLD))
    STAMP_ETC = "20261115T100000+0000"

    def setUp(self):
        super().setUp()
        self.put("/etc/fstab", helpers.fixture("fresh-fstab") + POOL_LINE + "\n")
        self.put("/etc/locale.conf", "LANG=en_US.UTF-8\n")
        self.put("/etc/chrony.conf", "server fresh.example\n")
        self.mkdir("/etc/sudoers.d")
        self.backup(etc_diff=self.OLD_DIFF, etc_files=self.OLD)

    def runner(self, **kw):
        r = Fresh(self, pool_mounted=True, **kw)
        r.fresh_diff = self.FRESH_DIFF
        return r

    def test_taken_kept_and_never_as_the_plan_says(self):
        runner = self.runner()
        out, _ = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertIn("2 taken, 2 kept as on this system", out.out)
        self.assertIn("take  sudoers.d/90-tester: the old system changed it", out.out)
        self.assertIn("keep  locale.conf: %s" % etc.BOTH_WRITTEN, out.out)
        self.assertIn("  1 keep  chrony.conf: %s\n            2 differing lines" % etc.BOTH_WRITTEN, out.out)
        self.assertEqual(self.read("/etc/sudoers.d/90-tester"), "tester ALL=(ALL) ALL\n")
        self.assertEqual(self.read("/etc/foo/a.conf"), "a=1\n")  # its directory created from etc.tar
        self.assertEqual(self.read("/etc/locale.conf"), "LANG=en_US.UTF-8\n")  # written by both: the fresh one
        self.assertEqual(self.read("/etc/chrony.conf"), "server fresh.example\n")
        self.assertTrue(self.read("/etc/fstab").startswith(helpers.fixture("fresh-fstab")))  # a rule (E.23)
        self.assertIn(["restorecon", "-R", "/etc"], runner.restorecon)
        sums = json.loads(self.read(POOL + "/.atom-restore-restore/fresh-etc/sums.json"))
        self.assertEqual(sorted(sums), ["chrony.conf", "fstab", "locale.conf", "sudoers.d"])  # what existed here
        self.assertEqual(self.read(POOL + "/.atom-restore-restore/fresh-etc/config-diff.txt"), self.FRESH_DIFF)
        self.assertEqual(sorted(self.state()["steps"]["B6"]["taken"]), ["foo/a.conf", "sudoers.d/90-tester"])

    def test_a_declined_plan_then_a_switch_takes_the_file(self):
        out, _ = self.restore(self.runner(), answers=(True, False))  # phase B for home yes, /etc no
        self.assertIsInstance(out.code, errors.Declined)
        self.assertEqual(self.read("/etc/chrony.conf"), "server fresh.example\n")
        out, _ = self.restore(self.runner(), etc_take=["/etc/chrony.conf"])
        self.assertEqual(out.code, 0, out)
        self.assertIn("take  chrony.conf: %s (switched)" % etc.BOTH_WRITTEN, out.out)
        self.assertEqual(self.read("/etc/chrony.conf"), "server old.example\n")
        self.assertEqual(self.read("/etc/chrony.conf.before-restore." + self.STAMP_ETC), "server fresh.example\n")  # D7
        self.assertEqual(self.state()["etc_switches"], {"chrony.conf": "take"})

    def test_the_template_is_accepted_with_enter(self):
        """Section 8: Enter takes the defaults; nothing else is asked."""
        out, asked = self.restore(self.runner(), answers=(True, ""))  # Apply, the template of /etc
        self.assertEqual(out.code, 0, out)
        self.assertEqual(asked, ["Apply?", "Take these?"])  # the rest is part of `Apply?` (ADR-0132)
        self.assertEqual(self.read("/etc/chrony.conf"), "server fresh.example\n")
        self.assertEqual(self.state()["etc_switches"], {})

    def test_numbers_switch_items_then_apply(self):
        out, asked = self.restore(self.runner(), answers=(True, "n", "1 4", "", "y"))
        self.assertEqual(out.code, 0, out)
        self.assertEqual(asked, ["Apply?", "Take these?", "Numbers to switch (1-4), an empty line ends:",
                                 "Numbers to switch (1-4), an empty line ends:", "Apply?"])  # the gate, then the template's
        self.assertIn("1 take  chrony.conf: %s (switched)" % etc.BOTH_WRITTEN, out.out)
        self.assertEqual(self.read("/etc/chrony.conf"), "server old.example\n")
        self.assertFalse(self.exists("/etc/sudoers.d/90-tester"))
        self.assertEqual(self.state()["etc_switches"], {"chrony.conf": "take", "sudoers.d/90-tester": "keep"})

    def test_no_at_apply_goes_back_to_the_table(self):
        out, _ = self.restore(self.runner(), answers=(True, "n", "1", "", "n", "1", "", "y"))
        self.assertEqual(out.code, 0, out)
        self.assertEqual(self.read("/etc/chrony.conf"), "server fresh.example\n")
        self.assertEqual(self.state()["etc_switches"], {})

    def test_an_answer_not_offered_is_asked_again(self):
        out, asked = self.restore(self.runner(), answers=(True, "maybe", "n", "9", "x", "", "y"))
        self.assertEqual(out.code, 0, out)
        self.assertEqual(asked.count("Take these?"), 2)
        self.assertIn("Please answer n or y.", out.err)
        self.assertEqual(out.err.count("Please give numbers from 1 to 4."), 2)

    def test_q_and_the_end_of_input_stop_without_a_change(self):
        """`q`, Ctrl-C and no terminal (the end of input here) stop at the template: nothing written, nothing kept."""
        for answers in ((True, "n", "1", "", "q"), ("n", "1"), ()):  # `Apply?` is asked in the first run only (it is kept)
            out, _ = self.restore(self.runner(), answers=answers)
            self.assertIsInstance(out.code, errors.Declined, answers)
            self.assertIn("--etc-take PATH and --etc-keep PATH", str(out.code))
            self.assertFalse(self.exists("/etc/sudoers.d/90-tester"))
            self.assertNotIn("etc_switches", self.state())

    def test_a_switch_kept_from_an_earlier_run(self):
        """Section 8: the answers are kept once confirmed; a later run applies them and asks only `Apply?`."""
        out, _ = self.restore(self.runner(fail=["restorecon", "-R", "/etc"]), etc_keep=["locale.conf"])
        self.assertIsInstance(out.code, errors.Failure)
        out, asked = self.restore(self.runner())
        self.assertEqual(asked, ["Apply?"])  # the template's, over the kept answers; var and the reboot ask nothing
        self.assertIn("(the answers of an earlier run)", out.out)
        self.assertEqual(out.code, 0, out)
        self.assertEqual(self.read("/etc/locale.conf"), "LANG=en_US.UTF-8\n")

    def test_a_switch_for_a_file_outside_the_plan_stops(self):
        out, _ = self.restore(self.runner(), etc_take=["fstab"])
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("not in it: fstab", str(out.code))

    def test_a_rerun_after_a_crash_uses_the_reference_taken_first(self):
        crash = self.runner(fail=["restorecon", "-R", "/etc"])
        out, _ = self.restore(crash, etc_take=["locale.conf"])
        self.assertIsInstance(out.code, errors.Failure)
        self.assertEqual(self.read("/etc/locale.conf"), "LANG=de_DE.UTF-8\n")  # written before the crash
        resumed = self.runner()
        resumed.subvols = crash.subvols
        out, _ = self.restore(resumed)
        self.assertEqual(out.code, 0, out)
        self.assertNotIn(["ostree", "admin", "config-diff"], [c for c, _ in resumed.calls])
        self.assertEqual(self.state()["steps"]["B6"].get("found"), "already in place")
        self.assertEqual(self.read("/etc/locale.conf.before-restore." + self.STAMP_ETC), "LANG=en_US.UTF-8\n")

    def test_only_a_default_that_changed_is_flagged(self):
        """7.6, "Newer image": the bundle holds the image's default of each modified entry (E.2); the flag is set
        where the running image's default differs from it."""
        sums = {"chrony.conf": hashlib.sha256(b"server default.example\n").hexdigest(),
                "locale.conf": hashlib.sha256(b"LANG=C.UTF-8\n").hexdigest()}
        self.backup(etc_diff=self.OLD_DIFF, etc_files=self.OLD, extra={"usr-etc-sums.json": json.dumps(sums)})
        self.put("/usr/etc/chrony.conf", "server new-default.example\n")  # the new image changed it
        self.put("/usr/etc/locale.conf", "LANG=C.UTF-8\n")  # the same default
        out, _ = self.restore(self.runner(), etc_take=["chrony.conf", "locale.conf"])
        self.assertEqual(out.code, 0, out)
        self.assertIn("take  chrony.conf: %s (switched); overrides the default of the newer image" % etc.BOTH_WRITTEN,
                      out.out)
        self.assertIn("take  locale.conf: %s (switched)\n" % etc.BOTH_WRITTEN, out.out)

    def test_a_deletion_switched_moves_the_file_aside(self):
        self.backup(etc_diff=self.OLD_DIFF + "D    fuse.conf\n", etc_files=self.OLD)
        self.put("/etc/fuse.conf", "user_allow_other\n")
        out, _ = self.restore(self.runner(), etc_take=["fuse.conf"])
        self.assertEqual(out.code, 0, out)
        self.assertFalse(self.exists("/etc/fuse.conf"))
        self.assertEqual(self.read("/etc/fuse.conf.before-restore." + self.STAMP_ETC), "user_allow_other\n")
        self.assertEqual(self.state()["steps"]["B6"]["deleted"], ["fuse.conf"])

    def test_a_directory_that_exists_keeps_its_own_mode(self):
        os.chmod(self.path("/etc/sudoers.d"), 0o750)  # etc.tar records it with 0755
        out, _ = self.restore(self.runner())
        self.assertEqual(out.code, 0, out)
        self.assertEqual(os.stat(self.path("/etc/sudoers.d")).st_mode & 0o7777, 0o750)
        self.assertEqual(self.state()["steps"]["B6"]["directories"], ["foo"])

    def test_without_selinux_nothing_is_relabelled(self):
        runner = self.runner()
        runner.selinux = False
        out, _ = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertEqual(self.read("/etc/sudoers.d/90-tester"), "tester ALL=(ALL) ALL\n")
        self.assertEqual(runner.restorecon, [])

    def test_labels_that_restorecon_would_still_change_fail_the_step(self):
        runner = self.runner()
        runner.unlabeled = "Would relabel /etc/sudoers.d/90-tester from unlabeled_t to etc_t\n"
        runner.relabel_fixes = False
        out, _ = self.restore(runner)
        self.assertIsInstance(out.code, errors.VerificationError)
        self.assertIn("step B6 did not have its effect", str(out.code))
        self.assertNotIn("B6", self.state()["steps"])

    def test_a_dry_run_shows_the_plan_and_writes_nothing(self):
        self.restore(self.runner(), answers=(False,))  # phase A done, phase B for home declined
        runner = self.runner(dry_run=True)
        out, _ = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertIn("take  sudoers.d/90-tester", out.out)
        self.assertFalse(self.exists("/etc/sudoers.d/90-tester"))
        self.assertFalse(self.exists(POOL + "/.atom-restore-restore/fresh-etc"))

class FuzzTests(fuzz.ModuleRows, helpers.TestCase):
    module = "restore_etc"
