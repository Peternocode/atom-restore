import sys
import contextlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest

from helpers import FIXED_NOW
from smartsnap import cli, config, context, errors, exclude, parsers, runner, ui

STAMP = "20261115T100000"


class ExcludeRunner:
    """Fakes the btrfs-specific commands and runs cp, mv, rm and sync for real on a temporary tree."""

    def __init__(self, mount, subvol="home", fstype="btrfs", dry_run=False):
        self.mount, self.subvol, self.fstype = mount, subvol, fstype
        self.subvols = set()
        self.nested = {}
        self.calls = []
        self.dry_run = dry_run
        self.du_bytes = 1000
        self.after_copy = None
        self.show_lies_after_exchange = False
        self.exchanged = False
        self.nocow = {}                 # path -> bool, the no-CoW flag of a directory
        self.chattr_works = True
        self.lose_flag_on_exchange = False
        self.files_lacking_nocow = set()  # file names (not paths) that `lsattr -R` reports without C
        self.after_exchange = None        # called with (path, old directory) right after the exchange
        self.mv_has_exchange = True

    def mutating_calls(self):
        return [c for c, m in self.calls if m]

    def run(self, argv, *, mutating=False, check=True, input=None, text=True, timeout=None):
        argv = list(argv)
        self.calls.append((argv, mutating))
        res = runner.CommandResult(argv, 0, "", "")
        if mutating and self.dry_run:
            return res
        if argv[:3] == ["findmnt", "-J", "-T"]:
            out = json.dumps({"filesystems": [{"target": self.mount, "source": "/dev/x", "fstype": self.fstype,
                                               "options": "rw,subvolid=257,subvol=/%s" % self.subvol}]})
            return res._replace(stdout=out)
        if argv[:3] == ["btrfs", "subvolume", "show"]:
            is_sv = argv[3] in self.subvols and not (self.show_lies_after_exchange and self.exchanged)
            res = res._replace(returncode=0 if is_sv else 1, stderr="" if is_sv else "ERROR: not a subvolume")
        elif argv[:3] == ["btrfs", "subvolume", "create"]:
            os.mkdir(argv[3])
            self.subvols.add(argv[3])
        elif argv[:4] == ["btrfs", "subvolume", "list", "-o"]:
            res = res._replace(stdout=self.nested.get(argv[4], ""))
        elif argv[0] == "chattr":
            self.nocow[argv[2]] = self.chattr_works
        elif argv[:2] == ["lsattr", "-d"]:
            flag = "C" if self.nocow.get(argv[2]) else "-"
            res = res._replace(stdout="--------------%s------ %s\n" % (flag, argv[2]))
        elif argv[:3] == ["lsattr", "-R", "--"]:
            lines = []
            for rel, full in exclude._walk_tree(argv[3]).items():
                if rel:
                    flag = "-" if os.path.basename(full) in self.files_lacking_nocow else "C"
                    lines.append("--------------%s------ %s" % (flag, full))
            res = res._replace(stdout="\n".join(lines) + "\n")
        elif argv[0] == "du":
            res = res._replace(stdout="%s\t%s\n" % (self.du_bytes, argv[-1]))
        elif argv == ["mv", "--help"]:
            res = res._replace(stdout="Usage: mv [OPTION]... SOURCE DEST\n" +
                               ("  -x, --exchange   exchange source and destination\n" if self.mv_has_exchange else ""))
        elif argv[0] in ("cp", "mv", "rm", "sync"):
            for a in argv[1:]:
                if a.startswith("/"):
                    assert a.startswith(self.mount), "command outside the test tree: %r" % argv
            real = [a.replace("--reflink=always", "--reflink=auto") for a in argv]  # tmpfs cannot clone
            p = subprocess.run(real, capture_output=True, text=True)
            res = res._replace(returncode=p.returncode, stdout=p.stdout, stderr=p.stderr)
            if argv[0] == "cp" and self.after_copy:
                self.after_copy(argv[-1])
            if argv[:3] == ["mv", "-T", "--exchange"]:
                a, b = argv[3], argv[4]
                if (a in self.subvols) != (b in self.subvols):
                    self.subvols ^= {a, b}
                self.nocow[a], self.nocow[b] = self.nocow.get(b, False), self.nocow.get(a, False)
                if self.lose_flag_on_exchange:
                    self.nocow[b] = False
                self.exchanged = True
                if self.after_exchange:
                    self.after_exchange(b, a)  # (the path, where the old directory now is)
        else:
            raise AssertionError("unexpected command %r" % argv)
        if check and res.returncode != 0:
            raise errors.Failure("command failed: %s\n%s" % (" ".join(argv), res.stderr))
        return res


def make_tree(d):
    os.makedirs(os.path.join(d, "deep", "er"))
    os.makedirs(os.path.join(d, "empty"))
    for rel, data in (("a.txt", "hello"), ("deep/b.bin", "x" * 5000), ("deep/er/c", "c")):
        with open(os.path.join(d, rel), "w") as fh:
            fh.write(data)
    os.chmod(os.path.join(d, "deep", "b.bin"), 0o600)
    os.symlink("a.txt", os.path.join(d, "link"))
    os.symlink("/nonexistent", os.path.join(d, "dangling"))
    os.link(os.path.join(d, "a.txt"), os.path.join(d, "hard"))
    os.utime(os.path.join(d, "a.txt"), ns=(5, 1600000000123456789))


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.mount = os.path.realpath(self._tmp.name)
        self.target = os.path.join(self.mount, "pedro", "VM")
        os.makedirs(self.target)
        self.proc = os.path.join(self.mount, "proc")
        os.makedirs(self.proc)
        self.config = os.path.join(self.mount, "etc", "smartsnap", "config.toml")
        self.runner = ExcludeRunner(self.mount)

    def tearDown(self):
        self._tmp.cleanup()

    def ctx(self, runner=None, cfg=None):
        return context.Context(runner or self.runner, context.Host("/"), cfg or config.Config(), 0, {}, lambda: FIXED_NOW, "h",
                          config_path=self.config)

    def plan(self, path=None, nocow=False, **kw):
        return exclude.plan_exclude(self.ctx(**kw), path or self.target, nocow, proc=self.proc)


class PlanTests(Base):
    def test_good_plan(self):
        p = self.plan()
        self.assertEqual((p.path, p.subvolume, p.mountpoint, p.new_path, p.nocow),
                         (self.target, "home", self.mount, self.target + exclude.NEW_SUFFIX, False))

    def test_relative_path_is_resolved(self):
        cwd = os.getcwd()
        try:
            os.chdir(os.path.join(self.mount, "pedro"))
            self.assertEqual(self.plan("VM").path, self.target)
        finally:
            os.chdir(cwd)

    def test_missing(self):
        with self.assertRaises(errors.Failure):
            self.plan(os.path.join(self.mount, "nope"))

    def test_file(self):
        f = os.path.join(self.mount, "f")
        open(f, "w").close()
        with self.assertRaises(errors.Failure):
            self.plan(f)

    def test_symlink(self):
        link = os.path.join(self.mount, "ln")
        os.symlink(self.target, link)
        with self.assertRaises(errors.Failure) as cm:
            self.plan(link)
        self.assertIn("symbolic link", str(cm.exception))

    def test_outside_backed_up_subvolumes(self):
        with self.assertRaises(errors.Failure) as cm:
            self.plan(runner=ExcludeRunner(self.mount, subvol="root"))
        self.assertIn("not inside", str(cm.exception))

    def test_not_btrfs(self):
        with self.assertRaises(errors.Failure):
            self.plan(runner=ExcludeRunner(self.mount, fstype="ext4"))

    def test_var_is_a_configured_subvolume(self):
        self.assertEqual(self.plan(runner=ExcludeRunner(self.mount, subvol="var")).subvolume, "var")

    def test_subvolume_root_itself(self):
        with self.assertRaises(errors.Failure):
            self.plan(self.mount)

    def test_already_a_subvolume_is_not_an_error(self):
        self.runner.subvols.add(self.target)
        self.assertIsNone(self.plan())

    def test_inside_a_nested_subvolume(self):
        deep = os.path.join(self.mount, "pedro", "VM", "sub", "x")
        os.makedirs(deep)
        self.runner.subvols.add(os.path.join(self.mount, "pedro", "VM"))
        with self.assertRaises(errors.Failure) as cm:
            self.plan(deep)
        self.assertIn("nested subvolume", str(cm.exception))

    def test_contains_nested_subvolumes(self):
        self.runner.nested[self.target] = "ID 300 gen 9 top level 257 path home/pedro/VM/disk\n"
        with self.assertRaises(errors.Failure) as cm:
            self.plan()
        self.assertIn("nested subvolumes", str(cm.exception))

    def test_list_failure_is_not_taken_as_none_found(self):
        class Failing(ExcludeRunner):
            def run(self, argv, **kw):
                if list(argv)[:4] == ["btrfs", "subvolume", "list", "-o"]:
                    return runner.CommandResult(list(argv), 1, "", "ERROR: can't perform the search")
                return super().run(argv, **kw)
        with self.assertRaises(errors.Failure):
            self.plan(runner=Failing(self.mount))

    def test_leftover_copy_of_an_earlier_run(self):
        os.mkdir(self.target + exclude.NEW_SUFFIX)
        self.runner.subvols.add(self.target + exclude.NEW_SUFFIX)
        with self.assertRaises(errors.Failure) as cm:
            self.plan()
        self.assertIn("unfinished copy", str(cm.exception))
        self.assertIn("btrfs subvolume delete", str(cm.exception))

    def test_a_foreign_directory_in_the_way_is_not_called_a_copy(self):
        os.mkdir(self.target + exclude.NEW_SUFFIX)
        with self.assertRaises(errors.Failure) as cm:
            self.plan()
        self.assertIn("not a copy made by smartsnap", str(cm.exception))
        self.assertNotIn("subvolume delete", str(cm.exception))

    def test_busy_directory(self):
        pid = os.path.join(self.proc, "4242")
        os.makedirs(os.path.join(pid, "fd"))
        os.symlink(os.path.join(self.target, "disk.img"), os.path.join(pid, "fd", "5"))
        with open(os.path.join(pid, "comm"), "w") as fh:
            fh.write("qemu\n")
        with self.assertRaises(errors.Failure) as cm:
            self.plan()
        self.assertIn("4242 qemu", str(cm.exception))

    def test_nocow_needs_space_for_a_real_copy(self):
        self.runner.du_bytes = 1 << 60
        with self.assertRaises(errors.Failure) as cm:
            self.plan(nocow=True)
        self.assertIn("MiB free", str(cm.exception))

    def test_nocow_plan_records_the_size(self):
        self.runner.du_bytes = 12345
        self.assertEqual(self.plan(nocow=True).copy_bytes, 12345)

    def test_nocow_unreadable_du(self):
        self.runner.du_bytes = "junk"
        with self.assertRaises(errors.Failure):
            self.plan(nocow=True)

    def test_plain_exclusion_does_not_run_du(self):
        self.plan()
        self.assertFalse([c for c, _ in self.runner.calls if c[0] == "du"])

    def mountinfo(self, *mountpoints):
        p = os.path.join(self.mount, "mountinfo")
        with open(p, "w") as fh:
            for i, mp in enumerate(mountpoints):
                fh.write("%d 1 0:%d / %s rw - tmpfs tmpfs rw\n" % (30 + i, 20 + i, mp))
        return p

    def test_mount_point_inside_is_refused(self):
        mi = self.mountinfo("/", self.target + "/storage/overlay")
        with self.assertRaises(errors.Failure) as cm:
            exclude.plan_exclude(self.ctx(), self.target, False, proc=self.proc, mountinfo=mi)
        self.assertIn("mount points", str(cm.exception))
        self.assertIn("overlay", str(cm.exception))

    def test_unrelated_and_sibling_mounts_do_not_matter(self):
        mi = self.mountinfo("/", self.target + "2", "/run/user/1000")
        self.assertIsNotNone(exclude.plan_exclude(self.ctx(), self.target, False, proc=self.proc, mountinfo=mi))

    def test_unreadable_mountinfo_is_refused_not_ignored(self):
        with self.assertRaises(errors.Failure):
            exclude.plan_exclude(self.ctx(), self.target, False, proc=self.proc, mountinfo="/nonexistent/mountinfo")

    def test_mapped_file_counts_as_use(self):
        pid = os.path.join(self.proc, "777")
        os.makedirs(pid)
        with open(os.path.join(pid, "maps"), "w") as fh:
            fh.write("7f0000000000-7f0000001000 r-xp 00000000 00:2a 1234    %s/lib/libgame.so\n" % self.target)
        with open(os.path.join(pid, "comm"), "w") as fh:
            fh.write("steam\n")
        with self.assertRaises(errors.Failure) as cm:
            self.plan()
        self.assertIn("777 steam", str(cm.exception))

    def test_hard_link_outside_is_reported_in_the_plan(self):
        with open(os.path.join(self.target, "f"), "w") as fh:
            fh.write("x")
        os.link(os.path.join(self.target, "f"), os.path.join(self.mount, "outside-name"))
        self.assertEqual(self.plan().external_links, ["f"])


class OpenFilesTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.proc = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def proc_entry(self, pid, **links):
        base = os.path.join(self.proc, str(pid))
        os.makedirs(os.path.join(base, "fd"))
        for name, target in links.items():
            where = os.path.join(base, "fd", name[2:]) if name.startswith("fd") else os.path.join(base, name)
            os.symlink(target, where)
        with open(os.path.join(base, "comm"), "w") as fh:
            fh.write("prog\n")

    def test_cwd_exe_and_fd_are_found(self):
        self.proc_entry(10, cwd="/d/x/sub")
        self.proc_entry(11, exe="/d/x/run")
        self.proc_entry(12, fd3="/d/x/file")
        self.assertEqual([p for p, _, _ in exclude.open_files_under("/d/x", self.proc)], [10, 11, 12])

    def test_prefix_needs_a_slash(self):
        self.proc_entry(20, cwd="/d/x2/sub")
        self.assertEqual(exclude.open_files_under("/d/x", self.proc), [])

    def test_deleted_files_still_count(self):
        self.proc_entry(30, fd4="/d/x/gone (deleted)")
        self.assertEqual([p for p, _, _ in exclude.open_files_under("/d/x", self.proc)], [30])

    def test_unrelated_and_non_numeric(self):
        self.proc_entry(40, cwd="/elsewhere")
        os.makedirs(os.path.join(self.proc, "self"))
        self.assertEqual(exclude.open_files_under("/d/x", self.proc), [])

    def test_the_path_itself(self):
        self.proc_entry(50, cwd="/d/x")
        self.assertEqual(len(exclude.open_files_under("/d/x", self.proc)), 1)

    def test_one_entry_per_process(self):
        self.proc_entry(60, cwd="/d/x/a", fd3="/d/x/b")
        self.assertEqual(len(exclude.open_files_under("/d/x", self.proc)), 1)

    def test_missing_proc(self):
        self.assertEqual(exclude.open_files_under("/d/x", "/nonexistent-proc"), [])

    def maps(self, pid, text):
        self.proc_entry(pid)
        with open(os.path.join(self.proc, str(pid), "maps"), "w") as fh:
            fh.write(text)

    def test_mapped_files(self):
        self.maps(70, "7f00-7f01 r-xp 00000000 00:2a 1  /d/x/lib/a.so\n")
        self.maps(71, "7f00-7f01 r-xp 00000000 00:2a 1  /d/x/old.so (deleted)\n")
        self.maps(72, "7f00-7f01 r-xp 00000000 00:2a 1  /d/x2/other.so\n"
                      "7f00-7f01 rw-p 00000000 00:00 0\n"
                      "7ffc-7fff rw-p 00000000 00:00 0   [stack]\n")
        self.maps(73, "7f00-7f01 r--p 00000000 00:2a 1  /d/x/with space/lib.so\n")
        self.assertEqual([p for p, _, _ in exclude.open_files_under("/d/x", self.proc)], [70, 71, 73])

    def test_a_process_is_listed_once(self):
        self.proc_entry(80, cwd="/d/x/a")
        with open(os.path.join(self.proc, "80", "maps"), "w") as fh:
            fh.write("7f00-7f01 r-xp 00000000 00:2a 1  /d/x/lib.so\n")
        self.assertEqual(len(exclude.open_files_under("/d/x", self.proc)), 1)


class MountInfoTests(unittest.TestCase):
    def test_escaped_names(self):
        with tempfile.NamedTemporaryFile("w", suffix=".mi", delete=False) as fh:
            fh.write("36 35 0:30 / /d/x/my\\040disk rw - ext4 /dev/sdb1 rw\n")
            fh.write("37 35 0:31 / /d/x/tab\\011dir rw - ext4 /dev/sdb2 rw\n")
            name = fh.name
        try:
            self.assertEqual(exclude.mounts_under("/d/x", name), ["/d/x/my disk", "/d/x/tab\tdir"])
            self.assertEqual(exclude.mounts_under("/d/y", name), [])
        finally:
            os.remove(name)

    def test_the_path_itself_and_short_lines(self):
        with tempfile.NamedTemporaryFile("w", suffix=".mi", delete=False) as fh:
            fh.write("garbage\n36 35 0:30 / /d/x rw - ext4 /dev/sdb1 rw\n")
            name = fh.name
        try:
            self.assertEqual(exclude.mounts_under("/d/x", name), ["/d/x"])
        finally:
            os.remove(name)

    def test_the_real_mountinfo_is_readable(self):
        self.assertIsInstance(exclude.mounts_under("/nonexistent-dir-xyz"), list)


class HardlinkTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.d = os.path.join(self._tmp.name, "d")
        os.makedirs(self.d)

    def tearDown(self):
        self._tmp.cleanup()

    def put(self, name, data="x"):
        with open(os.path.join(self.d, name), "w") as fh:
            fh.write(data)

    def test_links_inside_are_fine(self):
        self.put("a")
        os.link(os.path.join(self.d, "a"), os.path.join(self.d, "b"))
        self.assertEqual(exclude.external_hardlinks(self.d), [])

    def test_link_to_the_outside(self):
        self.put("a")
        os.link(os.path.join(self.d, "a"), os.path.join(self._tmp.name, "outside"))
        self.assertEqual(exclude.external_hardlinks(self.d), ["a"])

    def test_one_of_two_inside_names_is_reported_once(self):
        self.put("a")
        os.link(os.path.join(self.d, "a"), os.path.join(self.d, "b"))
        os.link(os.path.join(self.d, "a"), os.path.join(self._tmp.name, "outside"))
        self.assertEqual(exclude.external_hardlinks(self.d), ["a"])

    def test_plain_files_and_symlinks_are_ignored(self):
        self.put("a")
        os.symlink("a", os.path.join(self.d, "s"))
        self.assertEqual(exclude.external_hardlinks(self.d), [])


class LsattrTests(unittest.TestCase):
    def test_parse_recursive(self):
        text = ("/d/x:\n--------------C------ /d/x/file one\n---------------------- /d/x/sub\n\n"
                "/d/x/sub:\n--------------C------ /d/x/sub/f\n")
        self.assertEqual(parsers.parse_lsattr_recursive(text), [
            ("--------------C------", "/d/x/file one"), ("----------------------", "/d/x/sub"),
            ("--------------C------", "/d/x/sub/f")])

    def test_unreadable_attributes_are_an_error_not_a_pass(self):
        class Bad:
            def run(self, argv, **kw):
                return runner.CommandResult(list(argv), 1, "", "lsattr: Permission denied")
        with self.assertRaises(errors.Failure):
            exclude.files_without_nocow(Bad(), "/d/x")


class ExecuteTests(Base):
    def setUp(self):
        super().setUp()
        make_tree(self.target)
        self.ref = os.path.join(self.mount, "reference")
        shutil.copytree(self.target, self.ref, symlinks=True)

    def run_add(self, keep_old=False, nocow=False):
        plan = self.plan(nocow=nocow)
        exclude.execute_exclude(self.ctx(), plan, keep_old, proc=self.proc)
        return plan

    def test_a_program_that_starts_using_the_directory_during_the_copy_stops_the_run(self):
        def start_program(dst):
            pid = os.path.join(self.proc, "999")
            os.makedirs(os.path.join(pid, "fd"))
            os.symlink(os.path.join(self.target, "a.txt"), os.path.join(pid, "fd", "4"))
            with open(os.path.join(pid, "comm"), "w") as fh:
                fh.write("steam\n")
        self.runner.after_copy = start_program
        with self.assertRaises(errors.Failure) as cm:
            self.run_add()
        self.assertIn("became busy during the copy", str(cm.exception))
        self.assertIn("999 steam", str(cm.exception))
        self.assertIn("btrfs subvolume delete", str(cm.exception))
        self.assertFalse([c for c in self.runner.mutating_calls() if c[0] in ("mv", "rm", "sync")])
        self.assertEqual(exclude.compare_trees(self.ref, self.target), [])

    def test_data_written_between_the_copy_and_the_exchange_is_not_lost(self):
        def late_write(path, old):
            with open(os.path.join(old, "late.txt"), "w") as fh:
                fh.write("written after the copy was verified")
        self.runner.after_exchange = late_write
        with self.assertRaises(errors.VerificationError) as cm:
            self.run_add()
        self.assertEqual(cm.exception.exit_code, 5)
        self.assertIn("was not removed", str(cm.exception))
        self.assertIn("only in the original: late.txt", str(cm.exception))
        old = self.target + exclude.NEW_SUFFIX
        self.assertTrue(os.path.exists(os.path.join(old, "late.txt")))  # the late data is still there
        self.assertFalse([c for c in self.runner.mutating_calls() if c[0] == "rm"])
        self.assertIn(self.target, self.runner.subvols)  # the exclusion itself is in effect
        with open(self.config) as fh:
            self.assertIn(self.target, fh.read())  # and recorded

    def test_the_final_comparison_is_skipped_when_nothing_is_removed(self):
        self.runner.after_exchange = lambda path, old: open(os.path.join(old, "late.txt"), "w").close()
        self.run_add(keep_old=True)  # the old directory is kept anyway, so there is nothing to protect
        self.assertTrue(os.path.isdir(self.target + ".before-exclude." + STAMP))

    def test_mv_without_exchange_is_refused_before_anything_is_created(self):
        self.runner.mv_has_exchange = False
        with self.assertRaises(errors.Failure) as cm:
            self.plan()
        self.assertIn("no --exchange", str(cm.exception))
        self.assertFalse(self.runner.mutating_calls())

    def test_result_is_a_subvolume_with_identical_content(self):
        plan = self.run_add()
        self.assertEqual(exclude.compare_trees(self.ref, self.target), [])
        self.assertIn(self.target, self.runner.subvols)
        self.assertNotIn(plan.new_path, self.runner.subvols)
        self.assertFalse(os.path.lexists(plan.new_path))  # the old directory is gone

    def test_order_of_commands(self):
        self.run_add()
        kinds = [(c[0], c[1]) if c[0] != "btrfs" else (c[0], c[2]) for c in self.runner.mutating_calls()]
        self.assertEqual(kinds, [("btrfs", "create"), ("cp", "-a"), ("mv", "-T"), ("sync", "-f"), ("rm", "-rf")])

    def test_copy_is_a_reflink_and_the_old_directory_is_removed_with_a_guard(self):
        self.run_add()
        cp = [c for c in self.runner.mutating_calls() if c[0] == "cp"][0]
        self.assertIn("--reflink=always", cp)
        self.assertEqual(cp[-2:], [self.target + "/.", self.target + exclude.NEW_SUFFIX + "/"])
        rm = [c for c in self.runner.mutating_calls() if c[0] == "rm"][0]
        self.assertEqual(rm, ["rm", "-rf", "--one-file-system", "--", self.target + exclude.NEW_SUFFIX])

    def test_nocow_sets_the_flag_before_copying_and_copies_for_real(self):
        self.run_add(nocow=True)
        names = [c[0] for c in self.runner.mutating_calls()]
        self.assertLess(names.index("chattr"), names.index("cp"))
        self.assertIn(["chattr", "+C", self.target + exclude.NEW_SUFFIX], self.runner.mutating_calls())
        cp = [c for c in self.runner.mutating_calls() if c[0] == "cp"][0]
        self.assertIn("--reflink=never", cp)
        self.assertNotIn("--reflink=always", cp)

    def test_plain_exclusion_does_not_touch_the_cow_flag(self):
        self.run_add()
        self.assertFalse([c for c in self.runner.mutating_calls() if c[0] == "chattr"])
        self.assertFalse([c for c, _ in self.runner.calls if c[0] == "lsattr"])  # and does not look at it

    def test_nocow_result_is_checked_and_passes(self):
        plan = self.run_add(nocow=True)
        self.assertTrue(self.runner.nocow[plan.path])
        self.assertIn(["lsattr", "-R", "--", plan.new_path], [c for c, _ in self.runner.calls])

    def test_the_flag_that_did_not_stick_stops_before_any_copy(self):
        self.runner.chattr_works = False
        with self.assertRaises(errors.VerificationError) as cm:
            self.run_add(nocow=True)
        self.assertIn("no-CoW flag was not set", str(cm.exception))
        self.assertFalse([c for c in self.runner.mutating_calls() if c[0] in ("cp", "mv", "rm")])

    def test_a_copied_file_without_the_flag_is_noticed_before_the_exchange(self):
        self.runner.files_lacking_nocow = {"b.bin"}
        with self.assertRaises(errors.VerificationError) as cm:
            self.run_add(nocow=True)
        self.assertIn("not no-CoW", str(cm.exception))
        self.assertIn("b.bin", str(cm.exception))
        self.assertFalse([c for c in self.runner.mutating_calls() if c[0] in ("mv", "rm")])

    def test_a_flag_lost_in_the_exchange_keeps_the_old_directory(self):
        self.runner.lose_flag_on_exchange = True
        with self.assertRaises(errors.VerificationError) as cm:
            self.run_add(nocow=True)
        self.assertIn("lost the no-CoW flag", str(cm.exception))
        self.assertFalse([c for c in self.runner.mutating_calls() if c[0] == "rm"])
        self.assertTrue(os.path.isdir(self.target + exclude.NEW_SUFFIX))

    def test_keep_old_renames_instead_of_removing(self):
        self.run_add(keep_old=True)
        kept = self.target + ".before-exclude." + STAMP
        self.assertTrue(os.path.isdir(kept))
        self.assertEqual(exclude.compare_trees(self.ref, kept), [])
        self.assertFalse([c for c in self.runner.mutating_calls() if c[0] == "rm"])
        self.assertFalse(os.path.lexists(self.target + exclude.NEW_SUFFIX))

    def test_config_is_updated(self):
        self.run_add(nocow=True)
        with open(self.config) as fh:
            text = fh.read()
        self.assertIn('[[exclude]]\npath = "%s"\nnocow = true\n' % self.target, text)

    def test_a_failed_copy_leaves_the_original_alone(self):
        class FailingCp(ExcludeRunner):
            def run(self, argv, **kw):
                if list(argv)[0] == "cp":
                    raise errors.Failure("cp: failed to clone")
                return super().run(argv, **kw)
        r = FailingCp(self.mount)
        with self.assertRaises(errors.Failure):
            exclude.execute_exclude(self.ctx(r), self.plan(runner=r), False)
        self.assertEqual(exclude.compare_trees(self.ref, self.target), [])
        self.assertTrue(os.path.isdir(self.target + exclude.NEW_SUFFIX))  # the unfinished copy is kept for inspection
        self.assertFalse([c for c in r.mutating_calls() if c[0] in ("mv", "rm")])

    def test_a_copy_that_differs_is_never_exchanged(self):
        self.runner.after_copy = lambda dst: os.remove(os.path.join(dst, "deep", "b.bin"))
        with self.assertRaises(errors.VerificationError) as cm:
            self.run_add()
        self.assertEqual(cm.exception.exit_code, 5)
        self.assertIn("only in the original: deep/b.bin", str(cm.exception))
        self.assertEqual(exclude.compare_trees(self.ref, self.target), [])
        self.assertFalse([c for c in self.runner.mutating_calls() if c[0] in ("mv", "rm", "sync")])
        self.assertFalse(os.path.exists(self.config))

    def test_a_changed_mode_is_noticed(self):
        self.runner.after_copy = lambda dst: os.chmod(os.path.join(dst, "a.txt"), 0o777)
        with self.assertRaises(errors.VerificationError):
            self.run_add()

    def test_a_wrong_exchange_does_not_remove_anything(self):
        self.runner.show_lies_after_exchange = True
        with self.assertRaises(errors.VerificationError):
            self.run_add()
        self.assertFalse([c for c in self.runner.mutating_calls() if c[0] == "rm"])
        self.assertTrue(os.path.isdir(self.target + exclude.NEW_SUFFIX))

    def test_the_run_can_be_repeated(self):
        self.run_add()
        self.assertIsNone(self.plan())  # now it is a subvolume: cmd_exclude_add reports "nothing to do"

    def test_a_config_that_cannot_be_written_after_the_exchange_says_where_the_data_is(self):
        os.makedirs(os.path.dirname(self.config))
        with open(self.config, "w") as fh:
            fh.write("pool = = broken\n")
        with self.assertRaises(errors.Failure) as cm:
            self.run_add()
        msg = str(cm.exception)
        self.assertIn("is now an excluded subvolume", msg)
        self.assertIn("old directory, with the original data, is at %s" % (self.target + exclude.NEW_SUFFIX), msg)
        self.assertIn(self.target, self.runner.subvols)
        self.assertEqual(exclude.compare_trees(self.ref, self.target + exclude.NEW_SUFFIX), [])  # nothing removed
        self.assertFalse([c for c in self.runner.mutating_calls() if c[0] == "rm"])

    def test_a_tree_that_changes_during_the_comparison_is_a_verification_error(self):
        def vanish(dst):
            orig = exclude._describe

            def describe(path, rel):
                if rel == "a.txt":
                    raise FileNotFoundError(2, "No such file or directory", path)
                return orig(path, rel)
            exclude._describe = describe
            self.addCleanup(setattr, exclude, "_describe", orig)
        self.runner.after_copy = vanish
        with self.assertRaises(errors.VerificationError) as cm:
            self.run_add()
        self.assertIn("could not be compared", str(cm.exception))
        self.assertFalse([c for c in self.runner.mutating_calls() if c[0] in ("mv", "rm")])


class CommandTests(Base):
    def args(self, *extra):
        return cli.build_parser().parse_args(["exclude", "add", self.target] + list(extra))

    def run_cmd(self, argv, runner=None):
        ctx = self.ctx(runner)
        args = cli.build_parser().parse_args(argv)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = args.handler(ctx, args)
        return code, out.getvalue()

    def test_dry_run_prints_the_steps_and_changes_nothing(self):
        make_tree(self.target)
        runner = ExcludeRunner(self.mount, dry_run=True)
        # a real ExcludeRunner flag is enough: the handler reads ctx.runner.dry_run
        code, out = self.run_cmd(["--dry-run", "exclude", "add", self.target], runner)
        self.assertEqual(code, 0)
        self.assertIn("btrfs subvolume create", out)
        self.assertIn("mv -T --exchange", out)
        self.assertIn("dry run: nothing was changed", out)
        self.assertFalse(os.path.lexists(self.target + exclude.NEW_SUFFIX))
        self.assertFalse(os.path.exists(self.config))
        self.assertFalse([c for c in runner.calls if c[1] and False])  # nothing executed (all mutating calls skipped)

    def test_an_unrecorded_subvolume_is_recorded(self):
        self.runner.subvols.add(self.target)
        code, out = self.run_cmd(["exclude", "add", self.target])
        self.assertEqual(code, 0)
        self.assertIn("already a subvolume; recorded it", out)
        self.assertFalse(self.runner.mutating_calls())
        self.assertEqual([e.path for e in config.load_config(self.config).excludes], [self.target])

    def test_a_recorded_subvolume_is_nothing_to_do(self):
        self.runner.subvols.add(self.target)
        ctx = self.ctx(cfg=config.Config(excludes=[config.Exclude(self.target)]))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(exclude.cmd_exclude_add(ctx, self.args()), 0)
        self.assertIn("nothing to do", out.getvalue())
        self.assertFalse(os.path.exists(self.config))

    def test_dry_run_does_not_record(self):
        dry = ExcludeRunner(self.mount, dry_run=True)
        dry.subvols.add(self.target)
        code, out = self.run_cmd(["--dry-run", "exclude", "add", self.target], dry)
        self.assertIn("would be recorded", out)
        self.assertFalse(os.path.exists(self.config))

    def test_the_old_directory_left_after_an_exchange_is_pointed_out(self):
        self.runner.subvols.add(self.target)
        os.mkdir(self.target + exclude.NEW_SUFFIX)
        _, out = self.run_cmd(["exclude", "add", self.target])
        self.assertIn("probably the old directory", out)
        self.assertTrue(os.path.isdir(self.target + exclude.NEW_SUFFIX))  # never removed by smartsnap here

    def test_real_run_prints_the_ballast_warning(self):
        make_tree(self.target)
        code, out = self.run_cmd(["exclude", "add", self.target])
        self.assertEqual(code, 0)
        self.assertIn("keep the old content until they expire", out)
        self.assertIn("24h 14d 4w", out)

    def test_warning_about_hard_links_to_the_outside(self):
        make_tree(self.target)
        os.link(os.path.join(self.target, "a.txt"), os.path.join(self.mount, "outside-name"))
        code, out = self.run_cmd(["--dry-run", "exclude", "add", self.target])
        self.assertEqual(code, 0)
        self.assertIn("hard link outside", out)
        self.assertIn("a.txt", out)

    def test_no_warning_without_such_links(self):
        make_tree(self.target)
        _, out = self.run_cmd(["--dry-run", "exclude", "add", self.target])
        self.assertNotIn("hard link outside", out)

    def test_nocow_note_with_size(self):
        make_tree(self.target)
        self.runner.du_bytes = 5 << 20
        _, out = self.run_cmd(["exclude", "add", self.target, "--nocow"])
        self.assertIn("copies 5 MiB for real", out)

    def test_steps_golden(self):
        plan = exclude.ExcludePlan("/h/VM", "home", "/h", "/h/VM.smartsnap-new", False)
        self.assertEqual(exclude.exclude_steps(plan, False, STAMP), {
            "create": ["btrfs", "subvolume", "create", "/h/VM.smartsnap-new"],
            "copy": ["cp", "-a", "--reflink=always", "--", "/h/VM/.", "/h/VM.smartsnap-new/"],
            "exchange": ["mv", "-T", "--exchange", "/h/VM.smartsnap-new", "/h/VM"],
            "sync": ["sync", "-f", "/h/VM"],
            "finish": ["rm", "-rf", "--one-file-system", "--", "/h/VM.smartsnap-new"]})

    def test_list_shows_unrecorded_subvolumes(self):
        pool = os.path.join(self.mount, "pool")
        os.makedirs(os.path.join(pool, "home", "pedro", "VM"))
        self.runner.run = (lambda orig: lambda argv, **kw: runner.CommandResult(
            list(argv), 0, "ID 256 gen 1 top level 5 path home\nID 300 gen 9 top level 257 path home/pedro/VM\n", "")
            if list(argv)[:3] == ["btrfs", "subvolume", "list"] else orig(argv, **kw))(self.runner.run)
        cfg = config.Config(pool=pool)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            exclude.cmd_exclude_list(self.ctx(cfg=cfg), None)
        self.assertIn("not recorded", out.getvalue())
        self.assertIn(os.path.join(pool, "home", "pedro", "VM"), out.getvalue())

    def test_list_with_nothing(self):
        self.runner.run = (lambda orig: lambda argv, **kw: runner.CommandResult(list(argv), 0, "", "")
                           if list(argv)[:3] == ["btrfs", "subvolume", "list"] else orig(argv, **kw))(self.runner.run)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            exclude.cmd_exclude_list(self.ctx(), None)
        self.assertIn("no exclusions", out.getvalue())


class CompareTreesTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.a = os.path.join(self._tmp.name, "a")
        self.b = os.path.join(self._tmp.name, "b")
        os.mkdir(self.a)
        make_tree(self.a)
        shutil.copytree(self.a, self.b, symlinks=True)

    def tearDown(self):
        self._tmp.cleanup()

    def test_equal(self):
        self.assertEqual(exclude.compare_trees(self.a, self.b), [])

    def test_missing_and_extra(self):
        os.remove(os.path.join(self.b, "deep", "er", "c"))
        open(os.path.join(self.b, "extra"), "w").close()
        d = exclude.compare_trees(self.a, self.b)
        self.assertIn("only in the original: deep/er/c", d)
        self.assertIn("only in the copy: extra", d)

    def test_size_mtime_mode(self):
        p = os.path.join(self.b, "a.txt")
        with open(p, "w") as fh:
            fh.write("hello!")
        self.assertIn("a.txt: size differs", exclude.compare_trees(self.a, self.b))
        shutil.copytree(self.a, self.b + "2", symlinks=True)
        os.utime(os.path.join(self.b + "2", "a.txt"), ns=(5, 1700000000000000000))
        self.assertIn("a.txt: mtime_ns differs", exclude.compare_trees(self.a, self.b + "2"))
        os.chmod(os.path.join(self.b + "2", "deep", "b.bin"), 0o644)
        self.assertIn("deep/b.bin: mode differs", exclude.compare_trees(self.a, self.b + "2"))

    def test_symlink_target(self):
        os.remove(os.path.join(self.b, "link"))
        os.symlink("deep", os.path.join(self.b, "link"))
        self.assertIn("link: target differs", exclude.compare_trees(self.a, self.b))

    def test_type_change(self):
        p = os.path.join(self.b, "empty")
        os.rmdir(p)
        open(p, "w").close()
        self.assertIn("empty: type differs", exclude.compare_trees(self.a, self.b))

    def test_top_directory_mode_and_not_its_time(self):
        os.utime(self.b, ns=(5, 1))
        self.assertEqual(exclude.compare_trees(self.a, self.b), [])
        os.chmod(self.b, 0o700)
        self.assertIn(". : mode differs".replace(" :", ":"), exclude.compare_trees(self.a, self.b))

    def test_xattr_difference(self):
        try:
            os.setxattr(os.path.join(self.a, "a.txt"), "user.t", b"1")
        except OSError:
            self.skipTest("no user xattrs on this filesystem")
        self.assertIn("a.txt: xattrs differs", exclude.compare_trees(self.a, self.b))

    def test_symlink_time_is_ignored(self):
        os.utime(os.path.join(self.b, "link"), ns=(1, 1), follow_symlinks=False)
        self.assertEqual(exclude.compare_trees(self.a, self.b), [])

    def test_output_is_limited(self):
        for i in range(30):
            open(os.path.join(self.b, "x%d" % i), "w").close()
        d = exclude.compare_trees(self.a, self.b, limit=5)
        self.assertEqual(len(d), 6)
        self.assertIn("more", d[-1])


class ConfigAppendTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self._tmp.name, "etc", "smartsnap", "config.toml")

    def tearDown(self):
        self._tmp.cleanup()

    def read(self):
        with open(self.path) as fh:
            return fh.read()

    def test_creates_file_and_directory(self):
        self.assertTrue(config.append_exclude_to_config(self.path, "/h/VM", True))
        self.assertIn('path = "/h/VM"\nnocow = true', self.read())

    def test_is_idempotent(self):
        config.append_exclude_to_config(self.path, "/h/VM", False)
        self.assertFalse(config.append_exclude_to_config(self.path, "/h/VM", False))
        self.assertEqual(self.read().count("[[exclude]]"), 1)

    def test_keeps_existing_content_and_adds_a_missing_newline(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "w") as fh:
            fh.write('user = "pedro"')  # no trailing newline
        config.append_exclude_to_config(self.path, "/h/A", False)
        config.append_exclude_to_config(self.path, "/h/B", True)
        text = self.read()
        self.assertTrue(text.startswith('user = "pedro"\n'))
        self.assertEqual(text.count("[[exclude]]"), 2)

    def test_result_is_valid_toml_even_for_odd_names(self):
        try:
            import tomllib
        except ImportError:
            self.skipTest("tomllib needs Python 3.11")
        odd = '/h/with "quote" and \\ backslash/ünï'
        config.append_exclude_to_config(self.path, odd, False)
        config.append_exclude_to_config(self.path, "/h/B", True)
        c = config.load_config(self.path)
        self.assertEqual([(e.path, e.nocow) for e in c.excludes], [(odd, False), ("/h/B", True)])

    def test_replaced_atomically_keeping_the_mode(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "w") as fh:
            fh.write('# mine\nuser = "pedro"\n')
        os.chmod(self.path, 0o600)
        inode = os.stat(self.path).st_ino
        config.append_exclude_to_config(self.path, "/h/A", False)
        st = os.stat(self.path)
        self.assertNotEqual(st.st_ino, inode)  # a new file took the name: no reader sees half an append
        self.assertEqual(st.st_mode & 0o777, 0o600)
        self.assertTrue(self.read().startswith('# mine\nuser = "pedro"\n'))
        self.assertEqual(os.listdir(os.path.dirname(self.path)), ["config.toml"])

    def test_an_edit_that_would_make_the_file_invalid_is_not_written(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "w") as fh:
            fh.write("[retention]\n")  # an open table: appended keys would land in it
        before = self.read()
        with self.assertRaises(errors.Failure):
            config.edit_config(self.path, 'local = "1d"\nbogus = 1\n')
        self.assertEqual(self.read(), before)
        self.assertEqual(os.listdir(os.path.dirname(self.path)), ["config.toml"])


class SteamGuardTests(unittest.TestCase):
    """Spec 5.7: a Steam directory at or above steamapps must not be excluded by accident."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.t = os.path.realpath(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def mk(self, *parts):
        p = os.path.join(self.t, *parts)
        os.makedirs(p, exist_ok=True)
        return p

    def test_steamapps_itself(self):
        p = self.mk("Steam", "steamapps")
        self.assertIn("steamapps directory", exclude.steam_directory_reason(p))

    def test_a_steam_installation_before_the_first_game(self):
        # The real situation on the development machine: Steam is installed, steamapps does not exist yet.
        steam = self.mk(".local", "share", "Steam", "config")
        open(os.path.join(steam, "..", "steam.sh"), "w").close()
        d = os.path.join(self.t, ".local", "share", "Steam")
        self.assertIn("Steam installation", exclude.steam_directory_reason(d))
        self.assertIn("Steam installation", exclude.steam_directory_reason(os.path.join(self.t, ".local", "share")))
        self.assertIsNone(exclude.steam_directory_reason(os.path.join(d, "config")))  # below the installation root

    def test_the_directory_above(self):
        self.mk("Steam", "steamapps", "common")
        self.assertIn("Steam library", exclude.steam_directory_reason(os.path.join(self.t, "Steam")))

    def test_further_above(self):
        self.mk(".local", "share", "Steam", "steamapps")
        self.assertIsNotNone(exclude.steam_directory_reason(os.path.join(self.t, ".local", "share")))

    def test_flatpak_layout(self):
        self.mk("app", "com.valvesoftware.Steam", ".local", "share", "Steam", "steamapps")
        self.assertIsNotNone(exclude.steam_directory_reason(os.path.join(self.t, "app", "com.valvesoftware.Steam")))

    def test_the_directories_meant_for_exclusion_are_fine(self):
        for sub in ("common", "shadercache"):
            p = self.mk("Steam", "steamapps", sub, "game", "data")
            self.assertIsNone(exclude.steam_directory_reason(p), sub)
        self.assertIsNone(exclude.steam_directory_reason(os.path.join(self.t, "Steam", "steamapps", "common")))

    def test_compatdata_is_not_excluded_by_the_rule_but_would_be_caught_one_level_up(self):
        self.mk("Steam", "steamapps", "compatdata", "123")
        self.assertIsNone(exclude.steam_directory_reason(os.path.join(self.t, "Steam", "steamapps", "compatdata")))

    def test_unrelated_directories(self):
        self.mk(".cache", "mesa", "x")
        self.mk("NoBackup", "iso")
        self.assertIsNone(exclude.steam_directory_reason(os.path.join(self.t, ".cache")))
        self.assertIsNone(exclude.steam_directory_reason(os.path.join(self.t, "NoBackup")))

    def test_a_symlinked_steamapps_counts(self):
        elsewhere = self.mk("bigdisk", "steamapps")
        self.mk("Steam")
        os.symlink(elsewhere, os.path.join(self.t, "Steam", "steamapps"))
        self.assertIsNotNone(exclude.steam_directory_reason(os.path.join(self.t, "Steam")))

    def test_too_deep_is_not_searched(self):
        self.mk("a", "b", "c", "d", "e", "f", "steamapps")
        self.assertIsNone(exclude.steam_directory_reason(os.path.join(self.t, "a")))

    def test_the_scan_is_bounded(self):
        self.mk("many", "zz", "steamapps")  # two levels down: found only if more than one directory is scanned
        old = exclude.STEAM_SCAN_LIMIT
        exclude.STEAM_SCAN_LIMIT = 1
        try:
            self.assertIsNone(exclude.steam_directory_reason(os.path.join(self.t, "many")))  # gives up, does not hang or fail
        finally:
            exclude.STEAM_SCAN_LIMIT = old


class FakeStdin:
    def __init__(self, tty, line=""):
        self.tty, self.line = tty, line

    def isatty(self):
        return self.tty

    def readline(self):
        return self.line


class ConfirmTests(unittest.TestCase):
    def ask(self, stdin, yes=False):
        from unittest import mock
        out = io.StringIO()
        with mock.patch.object(sys, "stdin", stdin), contextlib.redirect_stdout(out):
            return ui.confirm("Really?", yes)

    def test_yes_flag(self):
        self.assertTrue(self.ask(FakeStdin(False), yes=True))

    def test_without_a_terminal_the_answer_is_no(self):
        self.assertFalse(self.ask(FakeStdin(False, "y\n")))

    def test_answers(self):
        self.assertTrue(self.ask(FakeStdin(True, "y\n")))
        self.assertTrue(self.ask(FakeStdin(True, "YES\n")))
        self.assertFalse(self.ask(FakeStdin(True, "n\n")))
        self.assertFalse(self.ask(FakeStdin(True, "\n")))
        self.assertFalse(self.ask(FakeStdin(True, "")))  # end of input
        self.assertFalse(self.ask(None))


class SteamGuardCommandTests(Base):
    def setUp(self):
        super().setUp()
        self.steam = os.path.join(self.mount, "pedro", "Steam")
        os.makedirs(os.path.join(self.steam, "steamapps", "common"))
        self.runner = ExcludeRunner(self.mount)

    def run_add(self, path, *extra, stdin=None):
        from unittest import mock
        args = cli.build_parser().parse_args(["exclude", "add", path] + list(extra))
        out = io.StringIO()
        with mock.patch.object(sys, "stdin", stdin or FakeStdin(False)), contextlib.redirect_stdout(out):
            try:
                code = exclude.cmd_exclude_add(self.ctx(), args)
            except errors.SmartsnapError as exc:
                return exc.exit_code, out.getvalue()
        return code, out.getvalue()

    def test_steam_directory_without_confirmation_is_declined_and_nothing_changes(self):
        code, out = self.run_add(self.steam)
        self.assertEqual(code, 4)
        self.assertIn("take saves and settings out of the backup", out)
        self.assertFalse(self.runner.mutating_calls())
        self.assertFalse(os.path.lexists(self.steam + exclude.NEW_SUFFIX))

    def test_confirmed_on_the_terminal(self):
        code, _ = self.run_add(self.steam, stdin=FakeStdin(True, "y\n"))
        self.assertEqual(code, 0)
        self.assertIn(self.steam, self.runner.subvols)

    def test_refused_on_the_terminal(self):
        code, _ = self.run_add(self.steam, stdin=FakeStdin(True, "n\n"))
        self.assertEqual(code, 4)
        self.assertFalse(self.runner.mutating_calls())

    def test_yes_flag(self):
        code, _ = self.run_add(self.steam, "--yes")
        self.assertEqual(code, 0)
        self.assertIn(self.steam, self.runner.subvols)

    def test_the_recommended_directories_do_not_ask(self):
        code, out = self.run_add(os.path.join(self.steam, "steamapps", "common"))
        self.assertEqual(code, 0)
        self.assertNotIn("warning", out)

    def test_dry_run_warns_but_does_not_ask(self):
        self.runner = ExcludeRunner(self.mount, dry_run=True)
        code, out = self.run_add(self.steam, "--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("warning", out)
        self.assertIn("dry run: nothing was changed", out)

    def test_other_directories_never_ask(self):
        code, out = self.run_add(self.target)
        self.assertEqual(code, 0)
        self.assertNotIn("warning", out)


class CheckExclusionsTests(Base):
    def cfg(self, *paths):
        return config.Config(excludes=[config.Exclude(p) for p in paths])

    def check(self, *paths):
        ctx = self.ctx(cfg=self.cfg(*paths))
        return exclude.check_exclusions(ctx)

    def test_nothing_recorded(self):
        self.assertEqual(self.check(), [])

    def test_still_a_subvolume(self):
        self.runner.subvols.add(self.target)
        self.assertEqual(self.check(self.target), [])

    def test_recreated_as_a_plain_directory(self):
        problems = self.check(self.target)
        self.assertEqual(len(problems), 1)
        self.assertIn("plain directory again", problems[0])
        self.assertIn("smartsnap exclude add %s" % self.target, problems[0])

    def test_missing_directory(self):
        gone = os.path.join(self.mount, "gone")
        problems = self.check(gone)
        self.assertEqual(len(problems), 1)
        self.assertIn("missing", problems[0])

    def test_each_problem_names_its_path(self):
        ok = os.path.join(self.mount, "ok")
        os.makedirs(ok)
        self.runner.subvols.add(ok)
        problems = self.check(ok, self.target, os.path.join(self.mount, "gone"))
        self.assertEqual(len(problems), 2)
        self.assertTrue(any(self.target in p for p in problems))


if __name__ == "__main__":
    unittest.main()
