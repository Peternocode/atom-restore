import json
import unittest

import helpers
from helpers import GIB, FakeRunner, fixture, lsblk_out, node
from smartsnap import blockdev, config, errors


class LsblkTests(helpers.Machine):
    def ask(self, rule, inverse=False, device="/dev/sdb2"):
        runner = FakeRunner([(["lsblk"], *rule)])
        return blockdev.lsblk(self.ctx(runner, config.Config()), device, inverse), runner

    def test_the_device_and_what_is_below_it_in_the_order_of_lsblk(self):
        tree = lsblk_out(node("/dev/sdb", "disk", 2 * GIB, model="WDC", children=[
            node("/dev/sdb1", fstype="vfat", label="EFI", uuid="1234-ABCD", mounts=["/boot/efi"]),
            node("/dev/sdb2", fstype="crypto_LUKS", uuid="0e1c2d3f")]))
        entries, runner = self.ask((0, tree, ""), device="/dev/sdb")
        self.assertEqual([(e.path, e.type, e.parent) for e in entries],
                         [("/dev/sdb", "disk", None), ("/dev/sdb1", "part", "sdb"), ("/dev/sdb2", "part", "sdb")])
        self.assertEqual((entries[0].size, entries[0].model), (2 * GIB, "WDC"))
        self.assertEqual((entries[1].fstype, entries[1].label, entries[1].mountpoints), ("vfat", "EFI", ["/boot/efi"]))
        self.assertEqual(runner.calls, [(["lsblk", "-J", "-b", "-o", blockdev.LSBLK_COLUMNS, "--", "/dev/sdb"], False)])

    def test_inverse_asks_for_what_the_device_is_made_of(self):
        _, runner = self.ask((0, lsblk_out(node("/dev/sdb2")), ""), inverse=True)
        self.assertIn("-s", runner.calls[0][0])

    def test_a_size_that_is_not_a_number_is_zero(self):
        entries, _ = self.ask((0, lsblk_out(node("/dev/sdb2", size="1.8T")), ""))
        self.assertEqual(entries[0].size, 0)

    def test_a_device_lsblk_cannot_read_is_a_failure_that_says_so(self):
        with self.assertRaises(errors.Failure) as cm:
            self.ask((32, "", "lsblk: /dev/nope: not a block device"), device="/dev/nope")
        self.assertIn("/dev/nope is not a block device", str(cm.exception))

    def test_the_recorded_lsblk_output_is_read(self):
        runner = FakeRunner([(["lsblk"], 0, fixture("lsblk.json"), "")])
        entries = blockdev.lsblk(self.ctx(runner, config.Config()), "/dev/sda")
        self.assertIn("sda1", [e.name for e in entries])
        self.assertTrue(all(e.path.startswith("/dev/") for e in entries))


class ModelTests(unittest.TestCase):
    def entries(self, *models):
        return [blockdev.Entry("/dev/x", "x", "part", 0, m, None, None, None, [], None) for m in models]

    def test_the_model_is_the_one_of_the_disk_not_of_the_partition(self):
        self.assertEqual(blockdev.model_of(self.entries(None, "  WDC WD10EZEX-00  ")), "WDC WD10EZEX-00")

    def test_none_when_no_ancestor_has_one(self):
        self.assertEqual(blockdev.model_of(self.entries(None, " ")), "")


class SystemPathsTests(helpers.Machine):
    def paths(self, runner):
        return blockdev.system_paths(self.ctx(runner, config.Config()))

    def test_everything_the_pool_root_boot_and_var_are_made_of(self):
        inverse = lsblk_out(node("/dev/mapper/luks-sys", "crypt", children=[node("/dev/nvme0n1p6", "part")]))
        runner = FakeRunner([(["findmnt", "-n", "-o", "SOURCE", "-M"], 0, "/dev/mapper/luks-sys[/root]\n", ""),
                             (["lsblk"], 0, inverse, "")])
        self.assertEqual(self.paths(runner), {"/dev/mapper/luks-sys", "/dev/nvme0n1p6"})

    def test_a_mount_that_is_not_a_device_is_ignored(self):
        runner = FakeRunner([(["findmnt"], 0, "overlay\n", "")])
        self.assertEqual(self.paths(runner), set())

    def test_when_lsblk_cannot_follow_the_source_the_source_itself_counts(self):
        runner = FakeRunner([(["findmnt"], 0, "/dev/sdz9\n", ""), (["lsblk"], 1, "", "no")])
        self.assertEqual(self.paths(runner), {"/dev/sdz9"})


class HolderTests(helpers.Machine):
    """The disk under a backup root (E.21): one answer for the LUKS UUID of `restore system` and the lines of C4."""

    def holder(self, rules):
        return blockdev.holder_of(self.ctx(FakeRunner(rules), config.Config()), "/run/media/backup/sub")

    def test_a_mount_of_a_subvolume_below_the_path_names_its_device_and_luks_container(self):
        inverse = lsblk_out(node("/dev/mapper/luks-a", "crypt", fstype="btrfs", children=[
            node("/dev/sdb2", fstype="crypto_LUKS", uuid="0e1c2d3f")]))
        runner_rules = [(["findmnt", "-n", "-o", "SOURCE", "--target", "/run/media/backup/sub"], 0,
                         "/dev/mapper/luks-a[/snapshots]\n", ""), (["lsblk"], 0, inverse, "")]
        h = self.holder(runner_rules)
        self.assertEqual((h.source, h.luks.path, h.luks.uuid), ("/dev/mapper/luks-a", "/dev/sdb2", "0e1c2d3f"))

    def test_a_plain_disk_has_no_luks_and_a_source_that_is_no_device_no_holder(self):
        plain = lsblk_out(node("/dev/vdz1", fstype="btrfs"))
        self.assertEqual(self.holder([(["findmnt"], 0, "/dev/vdz1\n", ""), (["lsblk"], 0, plain, "")]),
                         blockdev.Holder("/dev/vdz1", None))
        self.assertEqual(self.holder([(["findmnt"], 0, "/dev/vdz1\n", ""), (["lsblk"], 1, "", "no")]),
                         blockdev.Holder("/dev/vdz1", None))
        self.assertIsNone(self.holder([(["findmnt"], 0, "overlay\n", "")]))
        self.assertIsNone(self.holder([(["findmnt"], 1, "", "")]))


class LuksDevicesTests(helpers.Machine):
    def found(self, rule):
        return blockdev.luks_devices(self.ctx(FakeRunner([(["lsblk"], *rule)]), config.Config()))

    def test_by_lower_case_uuid(self):
        out = json.dumps({"blockdevices": [
            {"name": "sdb2", "path": "/dev/sdb2", "uuid": "0E1C2D3F-AAAA", "fstype": "crypto_LUKS"},
            {"name": "sdb1", "path": "/dev/sdb1", "uuid": "1234", "fstype": "vfat"}]})
        self.assertEqual(self.found((0, out, "")), {"0e1c2d3f-aaaa": "/dev/sdb2"})

    def test_a_missing_path_is_built_from_the_name(self):
        out = json.dumps({"blockdevices": [{"name": "sdb2", "uuid": "abc", "fstype": "crypto_LUKS"}]})
        self.assertEqual(self.found((0, out, "")), {"abc": "/dev/sdb2"})

    def test_nothing_found_when_lsblk_fails(self):
        self.assertEqual(self.found((1, "", "boom")), {})


if __name__ == "__main__":
    unittest.main()
