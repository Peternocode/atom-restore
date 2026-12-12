"""blackbox.py: the copy of the history of a restore on a volume that is not the system's (ADR-0117, ADR-0126)."""
import json
import os

import helpers
from smartsnap import blackbox, config

POOL = helpers.POOL
RUN_DIR = POOL + "/.atom-restore-restore"
BOX_DIR = "/run/media/pedro/BOX"


def lsblk(*volumes):
    """`lsblk -J` of volumes given as (path, label, mountpoints)."""
    return json.dumps({"blockdevices": [
        {"name": p.rsplit("/", 1)[1], "path": p, "type": "part", "label": label, "fstype": "ext4" if label else None,
         "mountpoints": points or [None]} for p, label, points in volumes]})


class OpenTests(helpers.World):
    def box(self, setting, rules=(), dry_run=False):
        runner = helpers.FakeRunner(list(rules), dry_run=dry_run)
        with_out = helpers.call(blackbox.open_box, self.make_ctx(runner), setting, POOL)
        return with_out, runner

    def listing(self, *volumes):
        return [(("lsblk",), 0, lsblk(*volumes), "")]

    def test_off_and_a_dry_run_use_nothing_and_run_nothing(self):
        for setting, dry in (("off", False), ("on", True)):
            out, runner = self.box(setting, dry_run=dry)
            self.assertIsNone(out.code, setting)
            self.assertEqual((runner.calls, out.err), ([], ""))

    def test_one_mounted_volume_with_the_label_is_used_where_it_is_mounted(self):
        out, runner = self.box("on", self.listing(("/dev/sdb1", blackbox.LABEL, [BOX_DIR]), ("/dev/sda1", "other", None)))
        self.assertEqual((out.code.root, out.code.mounted_here, out.err), (BOX_DIR, False, ""))
        self.assertEqual(runner.mutating_calls(), [])

    def test_a_label_in_capitals_is_the_label_and_a_cut_one_is_not(self):
        # FAT keeps labels in capitals (ADR-0128); the first 16 characters of a long name are what ext4 would keep
        out, _ = self.box("on", self.listing(("/dev/sdb1", "ATOM-BOX", [BOX_DIR])))
        self.assertEqual((out.code.root, out.err), (BOX_DIR, ""))
        out, _ = self.box("on", self.listing(("/dev/sdb1", "atom-restore-bla", [BOX_DIR])))
        self.assertIsNone(out.code)
        self.assertIn("no volume has the label", out.err)

    def test_a_volume_nothing_mounted_is_mounted_by_its_device_not_by_the_label(self):
        out, runner = self.box("on", self.listing(("/dev/sdb1", blackbox.LABEL, None)) + [
            (("mkdir",), 0, "", ""), (("mount",), 0, "", ""), (("umount",), 0, "", "")])
        self.assertEqual((out.code.root, out.code.mounted_here), (blackbox.MOUNT_AT, True))
        self.assertEqual(runner.mutating_calls(), [["mkdir", "-p", blackbox.MOUNT_AT],
                                                   ["mount", "/dev/sdb1", blackbox.MOUNT_AT]])
        out.code.close()
        self.assertEqual(runner.mutating_calls()[-1], ["umount", blackbox.MOUNT_AT])

    def test_a_mount_that_fails_is_said_and_the_box_is_not_used(self):
        out, _ = self.box("on", self.listing(("/dev/sdb1", blackbox.LABEL, None)) + [
            (("mkdir",), 0, "", ""), (("mount",), 32, "", "wrong fs type")])
        self.assertIsNone(out.code)
        self.assertIn("/dev/sdb1 could not be mounted", out.err)

    def test_two_volumes_with_the_label_are_refused_and_named(self):
        out, runner = self.box("on", self.listing(("/dev/sdb1", blackbox.LABEL, [BOX_DIR]), ("/dev/sdc1", blackbox.LABEL, None)))
        self.assertIsNone(out.code)
        self.assertIn("2 volumes have the label", out.err)
        self.assertIn("/dev/sdb1 at " + BOX_DIR, out.err)
        self.assertIn("/dev/sdc1", out.err)
        self.assertIn("blackbox.volume PATH", out.err)
        self.assertEqual(runner.mutating_calls(), [])

    def test_no_volume_with_the_label_is_said(self):
        out, _ = self.box("on", self.listing(("/dev/sda1", "other", None)))
        self.assertIsNone(out.code)
        self.assertIn("no volume has the label %s" % blackbox.LABEL, out.err)

    def test_a_listing_that_fails_is_not_taken_for_no_volume(self):
        out, _ = self.box("on", [(("lsblk",), 1, "", "boom")])
        self.assertIsNone(out.code)
        self.assertIn("could not be listed (lsblk failed (exit 1))", out.err)

    def test_a_folder_is_used_as_it_is_whatever_its_label(self):
        self.put(BOX_DIR + "/keep", "x")
        out, _ = self.box(BOX_DIR)
        self.assertEqual(out.code.root, BOX_DIR)

    def test_a_folder_on_the_file_system_of_the_pool_is_said_to_not_survive_a_reinstall(self):
        self.put(BOX_DIR + "/keep", "x")
        self.put(POOL + "/keep", "x")
        out, _ = self.box(BOX_DIR)
        self.assertIsNotNone(out.code)
        self.assertIn("on the file system of the pool", out.err)

    def test_a_path_that_is_not_a_folder_is_said(self):
        out, _ = self.box("/nowhere/at/all")
        self.assertIsNone(out.code)
        self.assertIn("/nowhere/at/all is not a folder that can be written", out.err)


class CopyTests(helpers.World):
    def setUp(self):
        super().setUp()
        self.put(RUN_DIR + "/state.json", '{"a": 1}')
        self.put(RUN_DIR + "/run.log", "text\n")
        self.put(RUN_DIR + "/atom-restore", "the tool")
        self.put(BOX_DIR + "/keep", "x")
        self.runner = helpers.FakeRunner([(("sync",), 0, "", "")])
        self.box = blackbox.BlackBox(self.make_ctx(self.runner), BOX_DIR, False)
        self.run_dir = BOX_DIR + "/" + blackbox.FOLDER + "/20261212T100000Z"

    def test_the_files_of_the_run_are_copied_without_the_copy_of_the_tool_and_flushed(self):
        self.box.copy(RUN_DIR, "20261212T100000Z")
        self.assertEqual(sorted(os.listdir(self.path(self.run_dir))), ["run.log", "state.json"])
        self.assertEqual(self.read(self.run_dir + "/state.json"), '{"a": 1}')
        self.assertEqual(self.runner.mutating_calls(), [["sync"]])

    def test_a_later_copy_replaces_the_earlier_one_of_the_same_run(self):
        self.box.copy(RUN_DIR, "20261212T100000Z")
        self.put(RUN_DIR + "/state.json", '{"a": 2}')
        self.box.copy(RUN_DIR, "20261212T100000Z")
        self.assertEqual(self.read(self.run_dir + "/state.json"), '{"a": 2}')

    def test_a_copy_that_fails_is_said_once_and_the_later_ones_do_nothing(self):
        self.put(BOX_DIR + "/" + blackbox.FOLDER, "a file where the folder should be")
        out = helpers.call(self.box.copy, RUN_DIR, "20261212T100000Z")
        self.assertIn("the black box at %s stops here" % BOX_DIR, out.err)
        again = helpers.call(self.box.copy, RUN_DIR, "20261212T100000Z")
        self.assertEqual(again.err, "")

    def test_close_unmounts_only_what_this_program_mounted(self):
        self.box.close()
        self.assertEqual(self.runner.mutating_calls(), [])


class SettingTests(helpers.TestCase):
    def test_what_the_setting_says_when_it_is_switched_on(self):
        self.assertEqual(blackbox.told("off"), [])
        self.assertIn("labelled %s" % blackbox.LABEL, blackbox.told("on")[0])
        self.assertIn("/mnt/box", blackbox.told("/mnt/box")[0])
        self.assertIn("not encrypted", blackbox.told("on")[0])

    def test_the_configuration_accepts_off_on_and_a_plain_absolute_path_only(self):
        for good in ("off", "on", "/run/media/pedro/BOX"):
            config.validate_config(config.Config(blackbox=config.BlackBox(good)))
        for bad in ("", "yes", "relative/path", "/a/../b", "/a b"):
            with self.assertRaises(config.Failure, msg=bad):
                config.validate_config(config.Config(blackbox=config.BlackBox(bad)))
