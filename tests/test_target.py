import json
import unittest

import helpers
from smartsnap import config, errors, target

LUKS = "0e1c2d3f-4a5b-6c7d-8e9f-a0b1c2d3e4f5"
BTRFS = "1f2e3d4c-5b6a-7988-97a6-b5c4d3e2f101"
DISK = config.Target(LUKS, BTRFS, "disk-a")


def marker(**over):
    m = {"format": 1, "tool": "smartsnap", "target_id": LUKS, "luks_uuid": LUKS, "btrfs_uuid": BTRFS, "name": "disk-a"}
    m.update(over)
    return json.dumps(m)


class LayoutTests(unittest.TestCase):
    def test_the_directories_of_the_layout(self):
        self.assertEqual(target.directories(["home", "var"]), ["smartsnap", "bazzite_home", "bazzite_var"])
        self.assertEqual(target.subvolume_dir("home"), "bazzite_home")

    def test_the_key_file_is_named_by_the_lower_case_luks_uuid(self):
        self.assertEqual(target.key_path(LUKS.upper()), "/etc/smartsnap/keys/%s.key" % LUKS)


class CheckMarkerTests(helpers.World):
    def check(self, text, fs_uuid=BTRFS, disk=DISK):
        target.check_marker(text, disk, fs_uuid)

    def test_the_enrolled_disk_passes(self):
        self.check(marker())
        self.check(marker(target_id=LUKS.upper(), btrfs_uuid=BTRFS.upper()), fs_uuid=BTRFS.upper())

    def test_what_enroll_writes_passes(self):
        text = target.marker_text(self.make_ctx(helpers.FakeRunner([])), LUKS, BTRFS, "disk-a")
        self.check(text)
        written = json.loads(text)
        self.assertEqual((written["format"], written["tool"], written["target_id"], written["btrfs_uuid"]),
                         (1, "smartsnap", LUKS, BTRFS))  # the fields `send` relies on, written out literally

    def test_everything_else_is_refused_in_words_that_name_the_disk(self):
        cases = [
            (None, "no .smartsnap-target"),
            ("not json", "not a smartsnap marker"),
            ("[]", "not a smartsnap marker"),
            (marker(tool="other"), "not a smartsnap marker"),
            (marker(format=2), "not a smartsnap marker"),
            (marker(target_id="11111111-2222-3333-4444-555555555555"), "names another disk"),
            (marker(target_id=""), "names another disk (none)"),
            (marker(btrfs_uuid="11111111-2222-3333-4444-555555555555"), "not the one enrolled"),
        ]
        for text, words in cases:
            with self.assertRaises(errors.Failure, msg=text) as cm:
                self.check(text)
            self.assertIn(words, str(cm.exception), text)
            self.assertIn("disk-a", str(cm.exception), text)

    def test_the_marker_alone_is_not_enough_the_mounted_file_system_must_be_the_enrolled_one(self):
        # a marker copied onto another file system
        with self.assertRaises(errors.Failure) as cm:
            self.check(marker(), fs_uuid="99999999-2222-3333-4444-555555555555")
        self.assertIn("mounted 99999999", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
