import os
import unittest
from unittest import mock

import helpers
from helpers import FakeRunner, FsRunner
from smartsnap import cli, errors, restore_path

POOL = "/var/mnt/btr_pool"
LOCAL_DIR = POOL + "/_btrbk_snap"
DISK = "/mnt/disk"
DOCS = "/var/home/pedro/Documents"
STAMP = "20261115T100000+0000"  # helpers.FIXED_NOW


class RestoreWorld(helpers.World):
    def setUp(self):
        super().setUp()
        self.config_path = self.path("/etc/atom-restore/config.json")
        for name, text in (("home.20261114T1557", "old"), ("home.20261115T0002", "mid"), ("home.20261116T0123", "new")):
            self.put("%s/%s/pedro/Documents/a.txt" % (LOCAL_DIR, name), text)
            self.put("%s/%s/pedro/Documents/sub/b.txt" % (LOCAL_DIR, name), "b " + text)
        self.put(LOCAL_DIR + "/var.20261116T0123/lib/containers/storage/x", "container")
        self.put(DOCS + "/a.txt", "live")  # what is there now
        self.rules = [(["selinuxenabled"], 1, "", "")]

    def runner(self, *extra, **kwargs):
        return FsRunner(self.root, list(extra) + self.rules, **kwargs)

    def restore(self, *argv, runner=None, euid=0):
        runner = runner or self.runner()
        args = cli.build_parser().parse_args(["restore", "path"] + list(argv))
        ctx = self.make_ctx(runner, None, euid=euid, config_path=self.config_path)
        result = helpers.call(restore_path.cmd_restore_path, ctx, args)
        return result.code, result.out, runner

    def content(self, path):
        with open(self.path(path)) as fh:
            return fh.read()


class OriginalLocationTests(RestoreWorld):
    def test_the_newest_snapshot_comes_back_and_what_was_there_is_kept_beside_it(self):
        code, out, runner = self.restore(DOCS + "/a.txt")
        self.assertEqual(code, 0)
        self.assertEqual(self.content(DOCS + "/a.txt"), "new")
        self.assertEqual(self.content(DOCS + "/a.txt.before-restore." + STAMP), "live")  # never overwritten (D7)
        self.assertIn("restored " + DOCS + "/a.txt", out)
        self.assertIn("the previous version is at " + DOCS + "/a.txt.before-restore." + STAMP, out)

    def test_a_path_through_the_home_symlink_is_the_same_path(self):
        self.restore("/home/pedro/Documents/a.txt")
        self.assertEqual(self.content(DOCS + "/a.txt"), "new")

    def test_a_date_picks_the_older_snapshot(self):
        self.restore(DOCS + "/a.txt", "--date", "2026-11-15")
        self.assertEqual(self.content(DOCS + "/a.txt"), "mid")
        self.restore(DOCS + "/a.txt", "--date", "2026-11-14 16:00")
        self.assertEqual(self.content(DOCS + "/a.txt"), "old")
        # and the second restore moved aside what the first had put there, under its own name
        self.assertEqual(self.content(DOCS + "/a.txt.before-restore." + STAMP), "live")
        self.assertEqual(self.content(DOCS + "/a.txt.before-restore.%s-1" % STAMP), "mid")

    def test_a_file_that_is_not_there_now_needs_no_aside(self):
        os.remove(self.path(DOCS + "/a.txt"))
        _, out, _ = self.restore(DOCS + "/a.txt")
        self.assertEqual(self.content(DOCS + "/a.txt"), "new")
        self.assertEqual(os.listdir(self.path(DOCS)), ["a.txt"])
        self.assertNotIn("previous version", out)

    def test_a_directory_comes_back_with_everything_in_it(self):
        code, _, _ = self.restore(DOCS)
        self.assertEqual(code, 0)
        self.assertEqual(self.content(DOCS + "/sub/b.txt"), "b new")
        self.assertEqual(self.content(DOCS + ".before-restore." + STAMP + "/a.txt"), "live")

    def test_the_mode_and_the_time_are_those_of_the_snapshot(self):
        src = self.path(LOCAL_DIR + "/home.20261116T0123/pedro/Documents/a.txt")
        os.chmod(src, 0o600)
        os.utime(src, ns=(5, 1600000000123456789))
        self.restore(DOCS + "/a.txt")
        st = os.stat(self.path(DOCS + "/a.txt"))
        self.assertEqual((st.st_mode & 0o7777, st.st_mtime_ns), (0o600, 1600000000123456789))

    def test_the_commands_are_cp_with_reflink_and_a_rename_and_nothing_else(self):
        _, _, runner = self.restore(DOCS + "/a.txt")
        self.assertEqual([c[:3] if c[0] == "cp" else c[:1] for c in runner.mutating_calls()], [["mv"], ["cp", "-a", "--reflink=auto"]])


class RefusalTests(RestoreWorld):
    def assert_refused(self, words, *argv, **kw):
        before = self.content(DOCS + "/a.txt")
        code, _, runner = self.restore(*argv, **kw)
        self.assertIsInstance(code, errors.Failure)
        self.assertIn(words, str(code))
        self.assertFalse(runner.mutating_calls())
        self.assertEqual(self.content(DOCS + "/a.txt"), before)
        self.assertEqual(os.listdir(self.path(DOCS)), ["a.txt", "sub"] if os.path.isdir(self.path(DOCS + "/sub")) else ["a.txt"])

    def test_a_path_that_was_not_in_the_snapshot_names_the_snapshot(self):
        self.assert_refused("does not exist in the snapshot home.20261116T0123", DOCS + "/never-there.txt")

    def test_a_date_before_the_first_snapshot(self):
        self.assert_refused("no snapshot of home at or before 2026-01-01 23:59", DOCS + "/a.txt", "--date", "2026-01-01")

    def test_a_date_that_is_not_a_date(self):
        self.assert_refused("not a date", DOCS + "/a.txt", "--date", "last tuesday")

    def test_a_path_outside_the_backed_up_subvolumes(self):
        self.assert_refused("is not in a backed-up subvolume", "/etc/fstab")

    def test_a_directory_that_no_longer_exists_is_not_invented(self):
        self.put(LOCAL_DIR + "/home.20261116T0123/pedro/Gone/c.txt", "c")
        self.assert_refused("the directory %s/Gone does not exist" % "/var/home/pedro", "/var/home/pedro/Gone/c.txt")

    def test_a_whole_subvolume_is_not_restored_over_itself(self):
        self.assert_refused("`restore system`", "/var/home")


class ToTests(RestoreWorld):
    def test_into_a_new_directory(self):
        out_dir = "/var/tmp/restored"
        code, _, runner = self.restore(DOCS + "/a.txt", "--to", out_dir)
        self.assertEqual(code, 0)
        self.assertEqual(self.content(out_dir + "/a.txt"), "new")
        self.assertEqual(self.content(DOCS + "/a.txt"), "live")  # the original place is not touched
        self.assertEqual([c[:2] for c in runner.mutating_calls() if c[0] == "mkdir"], [["mkdir", "-p"]])

    def test_into_a_directory_that_already_has_the_name(self):
        self.put("/var/tmp/restored/a.txt", "there")
        self.restore(DOCS + "/a.txt", "--to", "/var/tmp/restored")
        self.assertEqual(self.content("/var/tmp/restored/a.txt"), "new")
        self.assertEqual(self.content("/var/tmp/restored/a.txt.before-restore." + STAMP), "there")

    def test_a_whole_subvolume_can_be_copied_elsewhere(self):
        code, _, _ = self.restore("/var/home", "--to", "/var/tmp/restored")
        self.assertEqual(code, 0)
        self.assertEqual(self.content("/var/tmp/restored/home/pedro/Documents/a.txt"), "new")

    def test_to_must_be_a_directory(self):
        self.put("/var/tmp/afile", "x")
        code, _, runner = self.restore(DOCS + "/a.txt", "--to", "/var/tmp/afile")
        self.assertIn("exists and is not a directory", str(code))
        self.assertFalse(runner.mutating_calls())


class DiskTests(RestoreWorld):
    """T-portable, as far as a unit test goes: a disk opened by hand, no configuration, no Bazzite checks."""

    def setUp(self):
        super().setUp()
        self.put(DISK + "/bazzite_home/home.20261115T0002/pedro/Documents/a.txt", "from the disk")
        self.put("/etc/atom-restore/config.json", "this is = = not json\n")

    def test_restored_from_the_disk_without_reading_the_configuration(self):
        code, out, _ = self.restore(DOCS + "/a.txt", "--backup-root", DISK, "--to", "/var/tmp/out")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.content("/var/tmp/out/a.txt"), "from the disk")
        self.assertIn("target", out)

    def test_from_local_ignores_the_disk(self):
        self.put("/etc/atom-restore/config.json", helpers.config_json())
        self.restore(DOCS + "/a.txt", "--backup-root", DISK, "--from", "local", "--to", "/var/tmp/out")
        self.assertEqual(self.content("/var/tmp/out/a.txt"), "new")

    def test_from_target_without_a_disk(self):
        code, _, _ = self.restore(DOCS + "/a.txt", "--from", "target")
        self.assertIsInstance(code, errors.PreconditionError)


class DryRunTests(RestoreWorld):
    def test_the_plan_is_shown_and_nothing_changes(self):
        runner = self.runner(dry_run=True)
        code, out, runner = self.restore(DOCS + "/a.txt", "--dry-run", runner=runner)
        self.assertEqual(code, 0)
        self.assertIn("from:  %s/home.20261116T0123/pedro/Documents/a.txt" % LOCAL_DIR, out)
        self.assertIn("renamed to %s/a.txt.before-restore.%s first" % (DOCS, STAMP), out)
        self.assertIn("dry run: nothing was changed", out)
        self.assertEqual(self.content(DOCS + "/a.txt"), "live")
        self.assertEqual(os.listdir(self.path(DOCS)), ["a.txt"])


class SafetyTests(RestoreWorld):
    CONTAINERS = "/var/lib/containers/storage/x"

    def setUp(self):
        super().setUp()
        self.put(self.CONTAINERS, "running")
        self.rules.append((["podman", "ps"], 0, "3f2a1b\n", ""))

    def test_rootful_containers_that_run_stop_a_restore_into_their_storage(self):
        code, _, runner = self.restore(self.CONTAINERS)
        self.assertIsInstance(code, errors.Failure)
        self.assertIn("rootful containers are running", str(code))
        self.assertFalse(runner.mutating_calls())
        self.assertEqual(self.content(self.CONTAINERS), "running")

    def test_with_no_container_running_it_goes_ahead(self):
        self.rules[-1] = (["podman", "ps"], 0, "", "")
        code, _, _ = self.restore(self.CONTAINERS)
        self.assertEqual(code, 0)
        self.assertEqual(self.content(self.CONTAINERS), "container")

    def test_other_paths_do_not_ask_podman(self):
        _, _, runner = self.restore(DOCS + "/a.txt")
        self.assertFalse([c for c, _ in runner.calls if c[0] == "podman"])

    def test_an_ordinary_user_is_not_asked_about_rootful_containers(self):
        self.rules[-1] = (["podman", "ps"], 0, "", "")
        _, _, runner = self.restore(self.CONTAINERS, euid=1000)
        self.assertFalse([c for c, _ in runner.calls if c[0] == "podman"])

    def test_no_podman_at_all_is_fine(self):
        runner = self.runner(missing=["podman"])
        code, _, _ = self.restore(self.CONTAINERS, runner=runner)
        self.assertEqual(code, 0)


class SelinuxTests(RestoreWorld):
    def labelled(self, runner):
        return [c for c in runner.mutating_calls() if c[0] == "restorecon"]

    def test_the_labels_are_restored_when_selinux_is_enabled(self):
        self.rules[0] = (["selinuxenabled"], 0, "", "")
        self.rules.append((["restorecon"], 0, "", ""))
        _, _, runner = self.restore(DOCS + "/a.txt")
        self.assertEqual(self.labelled(runner), [["restorecon", "-R", "--", self.path(DOCS + "/a.txt")]])

    def test_and_not_when_it_is_not(self):
        _, _, runner = self.restore(DOCS + "/a.txt")
        self.assertFalse(self.labelled(runner))
        _, _, runner = self.restore(DOCS + "/a.txt", runner=self.runner(missing=["selinuxenabled"]))
        self.assertFalse(self.labelled(runner))


class FailedCopyTests(RestoreWorld):
    def test_a_copy_that_fails_says_where_the_previous_version_is(self):
        runner = FakeRunner([(["selinuxenabled"], 1, "", ""), (["mv"], 0, "", ""), (["cp"], 1, "", "cp: no space left on device")])
        code, _, _ = self.restore(DOCS + "/a.txt", runner=runner)
        self.assertIsInstance(code, errors.Failure)
        text = str(code)
        self.assertIn("no space left on device", text)
        self.assertIn("the previous version is at %s/a.txt.before-restore.%s" % (DOCS, STAMP), text)
        self.assertIn("Remove what is left at %s/a.txt" % DOCS, text)

    def test_a_copy_that_leaves_nothing_behind_is_a_verification_error(self):
        os.remove(self.path(DOCS + "/a.txt"))
        runner = FakeRunner([(["selinuxenabled"], 1, "", ""), (["cp"], 0, "", "")])
        code, _, _ = self.restore(DOCS + "/a.txt", runner=runner)
        self.assertIsInstance(code, errors.VerificationError)
        self.assertEqual(code.exit_code, 5)

    def test_without_an_aside_the_message_says_nothing_was_in_the_way(self):
        os.remove(self.path(DOCS + "/a.txt"))
        runner = FakeRunner([(["cp"], 1, "", "boom")])
        code, _, _ = self.restore(DOCS + "/a.txt", runner=runner)
        self.assertIn("nothing was in the way", str(code))


class ProfileTests(unittest.TestCase):
    def test_portable(self):
        args = cli.build_parser().parse_args(["restore", "path", "/x"])
        self.assertIs(args.profile, cli.PORTABLE)


if __name__ == "__main__":
    unittest.main()


class RoomTests(RestoreWorld):
    """ADR-0129: a copy from another file system is held against the free space of where it goes, before it begins."""

    def room(self, device_of_source, free):
        """`_require_room` for a source that stats as on another device, `free` bytes free, a copy of free + 1."""
        real = os.stat

        def fake_stat(p, *a, **kw):
            result = real(p, *a, **kw)
            if "_btrbk_snap" in str(p):
                values = list(result)
                values[2] = device_of_source  # st_dev
                return os.stat_result(values)
            return result
        runner = FakeRunner([(["du", "-sb"], 0, "%d\tx\n" % (free + 1), "")])
        ctx = self.make_ctx(runner)
        with mock.patch.object(restore_path.os, "stat", side_effect=fake_stat), \
                mock.patch("smartsnap.context.fs_usage", return_value={"free_bytes": free}):
            restore_path._require_room(ctx, LOCAL_DIR + "/home.20261116T0123/pedro/Documents/a.txt", DOCS + "/a.txt")
        return runner

    def test_the_same_file_system_needs_no_measuring(self):
        runner = FakeRunner([])
        ctx = self.make_ctx(runner)
        restore_path._require_room(ctx, LOCAL_DIR + "/home.20261116T0123/pedro/Documents/a.txt", DOCS + "/a.txt")
        self.assertEqual(runner.calls, [])

    def test_a_copy_from_another_file_system_that_does_not_fit_is_refused(self):
        with self.assertRaises(errors.Failure) as cm:
            self.room(device_of_source=os.stat(self.root).st_dev + 7, free=1 << 30)
        self.assertIn("needs", str(cm.exception))
        self.assertIn("nothing was changed", str(cm.exception))
