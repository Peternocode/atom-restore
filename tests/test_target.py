import json
import os
import unittest

import fuzz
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


class ParseMarkerTests(unittest.TestCase):
    """D6, E.14: the one reading of the marker, used by `send` and `disk adopt` alike."""

    def test_the_fields_in_lower_case(self):
        self.assertEqual(target.parse_marker(marker(target_id=LUKS.upper(), luks_uuid=LUKS.upper()), "here"),
                         target.Marker(LUKS, BTRFS, "disk-a"))

    def test_a_marker_without_luks_uuid_is_read_by_target_id(self):
        m = json.loads(marker())
        del m["luks_uuid"]
        self.assertEqual(target.parse_marker(json.dumps(m), "here").luks_uuid, LUKS)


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
            (marker(format=2), "has format 2, which this version of smartsnap does not read"),
            (marker(luks_uuid="11111111-2222-3333-4444-555555555555"), "contradicts itself"),
            (marker(target_id="11111111-2222-3333-4444-555555555555", luks_uuid="11111111-2222-3333-4444-555555555555"),
             "names another disk"),
            (marker(target_id="", luks_uuid=""), "names another disk (none)"),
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


class OpenedDiskTests(helpers.World):
    """E.14: the one `cryptsetup open` and mount of a backup disk, for `send`, `disk enroll`, `disk adopt` and
    `restore system --device` (architecture review 2026-11-23: four copies whose cleanup had drifted apart)."""
    DEVICE, MAPPING, MOUNT = "/dev/sdz2", "smartsnap-x", "/run/smartsnap/x"

    def run_block(self, rules, inside=None, **open_kw):
        runner = helpers.FakeRunner(rules)
        ctx = self.make_ctx(runner)

        def body():
            with target.luks_opened(ctx, self.DEVICE, self.MAPPING, **open_kw) as mapper, \
                    target.mounted(ctx, mapper, self.MOUNT, "ro," + target.MOUNT_OPTIONS):
                if inside:
                    inside()
                return mapper
        return helpers.call(body), runner

    def commands(self, runner):
        return [c for c, _ in runner.calls]

    def test_opened_with_a_key_file_then_released_in_reverse_order(self):
        out, runner = self.run_block([(["cryptsetup"], 0, "", ""), (["mount"], 0, "", ""), (["umount"], 0, "", "")],
                                     key="/etc/smartsnap/keys/x.key")
        self.assertEqual(out.code, "/dev/mapper/smartsnap-x")
        self.assertEqual(self.commands(runner), [
            ["cryptsetup", "open", "--key-file", "/etc/smartsnap/keys/x.key", self.DEVICE, self.MAPPING],
            ["mount", "-o", "ro,compress=zstd:3,noatime", "/dev/mapper/smartsnap-x", self.MOUNT],
            ["umount", self.MOUNT], ["cryptsetup", "close", self.MAPPING]])
        self.assertTrue(os.path.isdir(self.path(self.MOUNT)))

    def test_a_passphrase_goes_on_stdin_and_read_only_is_asked_for(self):
        _, runner = self.run_block([(["cryptsetup"], 0, "", ""), (["mount"], 0, "", ""), (["umount"], 0, "", "")],
                                   passphrase="secret words", readonly=True)
        self.assertEqual(runner.calls[0][0], ["cryptsetup", "open", "--readonly", "--key-file=-", self.DEVICE, self.MAPPING])
        self.assertEqual(runner.inputs[0], "secret words")
        self.assertNotIn("secret words", " ".join(" ".join(c) for c, _ in runner.calls))

    def test_a_wrong_passphrase_opens_nothing_and_closes_nothing(self):
        out, runner = self.run_block([(["cryptsetup", "open"], 2, "", "No key available with this passphrase.\n")],
                                     passphrase="wrong")
        self.assertIsInstance(out.code, errors.Failure)
        self.assertIn("/dev/sdz2 could not be opened with that passphrase: No key available", str(out.code))
        self.assertEqual(len(runner.calls), 1)

    def test_an_error_inside_releases_both(self):
        def fail():
            raise errors.Failure("the real error")
        out, runner = self.run_block([(["cryptsetup"], 0, "", ""), (["mount"], 0, "", ""), (["umount"], 0, "", "")],
                                     inside=fail, key="k")
        self.assertEqual(str(out.code), "the real error")
        self.assertEqual(self.commands(runner)[-2:], [["umount", self.MOUNT], ["cryptsetup", "close", self.MAPPING]])

    def test_a_mount_that_will_not_go_is_detached_and_a_failed_release_does_not_hide_the_error(self):
        def fail():
            raise errors.Failure("the real error")
        rules = [(["cryptsetup", "open"], 0, "", ""), (["cryptsetup", "close"], 5, "", "busy\n"),
                 (["mount"], 0, "", ""), (["umount", "-l"], 0, "", ""), (["umount"], 32, "", "target is busy\n")]
        with self.assertLogs("smartsnap", "WARNING") as logs:
            out, runner = self.run_block(rules, inside=fail, key="k")
        self.assertEqual(str(out.code), "the real error")
        self.assertEqual(self.commands(runner)[-3:], [["umount", self.MOUNT], ["umount", "-l", self.MOUNT],
                                                      ["cryptsetup", "close", self.MAPPING]])
        self.assertEqual(len(logs.output), 2)  # `umount` and `cryptsetup close`; `umount -l` worked

    def test_a_release_command_that_cannot_start_is_logged_and_the_lazy_unmount_is_tried(self):
        """A missing or hanging `umount` (the runner raises instead of returning a code) is a failed release too."""
        runner = helpers.FakeRunner([], missing=("umount",))
        ctx = self.make_ctx(runner)
        with self.assertLogs("smartsnap", "WARNING") as logs:
            target.unmount(ctx, self.MOUNT)
        self.assertEqual(len(logs.output), 2)  # `umount`, then `umount -l`: neither raised
        self.assertIn("umount -l", logs.output[1])


class KeyOpensTests(helpers.World):
    """`key_opens` asks cryptsetup about one key slot and opens nothing (E.14, `disk adopt`)."""

    def ask(self, rc, **kw):
        runner = helpers.FakeRunner([(["cryptsetup", "open", "--test-passphrase"], rc, "", "")])
        return target.key_opens(self.make_ctx(runner), "/dev/sdz2", 1, **kw), runner

    def test_a_key_file_is_named_on_the_command_line(self):
        opens, runner = self.ask(0, key="/etc/smartsnap/keys/x.key")
        self.assertTrue(opens)
        self.assertEqual(runner.calls[0][0], ["cryptsetup", "open", "--test-passphrase", "--key-slot", "1",
                                              "--key-file", "/etc/smartsnap/keys/x.key", "/dev/sdz2"])

    def test_a_passphrase_goes_on_stdin(self):
        opens, runner = self.ask(2, passphrase="secret words")
        self.assertFalse(opens)
        self.assertEqual(runner.calls[0][0], ["cryptsetup", "open", "--test-passphrase", "--key-slot", "1",
                                              "--key-file=-", "/dev/sdz2"])
        self.assertEqual(runner.inputs[0], "secret words")


class FuzzTests(helpers.TestCase):
    """Broken versions of real input give a result or an error for the person, never a crash (fuzz.py, E.15)."""

    def test_broken_input_never_crashes_a_reader(self):
        found = fuzz.module_failures("target")
        self.assertTrue(found)
        for name, crashes in found.items():
            self.assertEqual([(t[:120], repr(e)) for t, e in crashes[:3]], [], name)


if __name__ == "__main__":
    unittest.main()
