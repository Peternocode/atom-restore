import datetime
import json
import unittest

import fuzz
import helpers
from helpers import fixture
from smartsnap import errors, parsers


class ConfigDiff(helpers.TestCase):
    def test_recorded(self):
        # Real output from the development machine (2026-11-15); the Wi-Fi profile name is replaced.
        e = parsers.parse_config_diff(fixture("ostree-config-diff.txt"))
        self.assertEqual(len(e), 104)
        self.assertEqual(e[0], parsers.ConfigDiffEntry("M", "group"))
        self.assertEqual({x.flag for x in e}, {"M", "A", "D"})
        self.assertIn(parsers.ConfigDiffEntry("A", "NetworkManager/system-connections/Wired connection 1.nmconnection"), e)
        self.assertIn(parsers.ConfigDiffEntry("A", "btrbk/btrbk.conf"), e)
        self.assertIn(parsers.ConfigDiffEntry("D", "systemd/system/multi-user.target.wants/flatpak-add-fedora-repos.service"), e)

    def test_recorded_lists_directories_as_entries(self):
        # config-diff names a directory as well as the files inside it; restore must not treat them as equals.
        paths = [x.path for x in parsers.parse_config_diff(fixture("ostree-config-diff.txt"))]
        self.assertIn("systemd/system.control", paths)
        self.assertIn("systemd/system.control/user.slice.d", paths)
        self.assertIn("btrbk", paths)

    def test_empty(self):
        self.assertEqual(parsers.parse_config_diff(""), [])

    def test_path_with_space(self):
        self.assertEqual(parsers.parse_config_diff("A    cups/my printer.conf\n")[0].path, "cups/my printer.conf")

    def test_garbage_is_an_error(self):
        with self.assertRaises(errors.ParseError):
            parsers.parse_config_diff("error: something\n")


class RpmOstree(helpers.TestCase):
    def test_fixture(self):
        d = parsers.parse_rpm_ostree_status(fixture("rpm-ostree-status.json"))
        self.assertEqual(d["reference"], "ostree-image-signed:docker://ghcr.io/ublue-os/bazzite-nvidia-open:stable")
        self.assertEqual(d["version"], "44.20261012.1")
        self.assertEqual(d["layered_requested"], [])
        self.assertTrue(d["digest"])

    def test_no_booted(self):
        with self.assertRaises(errors.ParseError):
            parsers.parse_rpm_ostree_status('{"deployments": [{"booted": false}]}')

    def test_not_image_based(self):
        with self.assertRaises(errors.ParseError):
            parsers.parse_rpm_ostree_status('{"deployments": [{"booted": true}]}')

    def test_a_kinoite_installed_from_its_iso_is_refused_by_its_branch(self):
        """M9: Fedora's ISO deploys an ostree branch, not a container image (Q26); the refusal names the branch."""
        with self.assertRaisesRegex(errors.ParseError, r"comes from the ostree branch fedora:fedora/44/x86_64/kinoite, "
                                                       r"not from a container image"):
            parsers.parse_rpm_ostree_status(fixture("kinoite-rpm-ostree-status.json"))

    def test_bad_json(self):
        with self.assertRaises(errors.ParseError):
            parsers.parse_rpm_ostree_status("nope")

    def test_image_name(self):
        self.assertEqual(parsers.image_name("ostree-image-signed:docker://ghcr.io/ublue-os/bazzite-nvidia-open:stable"),
                         "ghcr.io/ublue-os/bazzite-nvidia-open")
        self.assertEqual(parsers.image_name("ostree-unverified-registry:ghcr.io/x/y@sha256:abc"), "ghcr.io/x/y")
        self.assertEqual(parsers.image_name("docker://localhost:5000/img"), "localhost:5000/img")


class BtrbkSummary(helpers.TestCase):
    def test_the_recorded_summary_is_counted_and_the_legend_is_not(self):
        s = parsers.parse_btrbk_summary(fixture("btrbk-summary.txt"))
        self.assertEqual((s.full, s.incremental, s.deleted, s.errors), (1, 2, 1, []))

    def test_the_first_real_send_is_counted(self):
        # recorded 2026-11-16 on the host: home had three snapshots to send, var two; the first of each was full
        s = parsers.parse_btrbk_summary(fixture("btrbk-resume-first.txt"))
        self.assertEqual((s.full, s.incremental, s.deleted, s.errors), (2, 3, 0, []))

    def test_a_run_with_nothing_to_send_counts_nothing(self):
        s = parsers.parse_btrbk_summary(fixture("btrbk-resume-noaction.txt"))
        self.assertEqual(s, parsers.BtrbkSummary(0, 0, 0, []))

    def test_errors_are_returned_with_their_text(self):
        s = parsers.parse_btrbk_summary('>>> /t/var.1\n!!! Target "/t/bazzite_var" aborted: no space left\n')
        self.assertEqual((s.incremental, s.errors), (1, ['Target "/t/bazzite_var" aborted: no space left']))

    def test_rules_of_dashes_and_legend_lines_are_not_entries(self):
        text = "-" * 80 + "\n---  deleted subvolume\n***  received subvolume (non-incremental)\n>>>  x\n"
        self.assertEqual(parsers.parse_btrbk_summary(text), parsers.BtrbkSummary(0, 0, 0, []))

    def test_nothing_to_count_in_empty_output(self):
        self.assertEqual(parsers.parse_btrbk_summary(""), parsers.BtrbkSummary(0, 0, 0, []))


class Accounts(helpers.TestCase):
    def test_passwd(self):
        p = parsers.parse_passwd(fixture("etc-passwd"))
        self.assertEqual(p["pedro"], parsers.PasswdEntry("pedro", 1000, 1000, "/home/pedro", "/bin/bash"))
        self.assertEqual(p["root"].uid, 0)

    def test_usr_lib_passwd_has_system_users(self):
        self.assertGreater(len(parsers.parse_passwd(fixture("usr-lib-passwd"))), 20)

    def test_group(self):
        self.assertEqual(parsers.parse_group(fixture("etc-group"))["wheel"], 10)

    def test_bad_line(self):
        with self.assertRaises(errors.ParseError):
            parsers.parse_passwd("broken:line\n")
        with self.assertRaises(errors.ParseError):
            parsers.parse_group("broken\n")

    def test_comments_and_blank_lines_are_skipped_in_both(self):
        self.assertEqual(parsers.parse_group("# a comment\n\nwheel:x:10:pedro\n"), {"wheel": 10})
        self.assertEqual(list(parsers.parse_passwd("\n# c\nu:x:5:6:g:/h:/sh\n")), ["u"])


class Mounts(helpers.TestCase):
    def test_fstab(self):
        e = parsers.parse_fstab(fixture("fstab"))
        by_mp = {x.mountpoint: x for x in e}
        self.assertEqual(by_mp["/home"].options["subvol"], "home")
        self.assertEqual(by_mp["/var"].options["subvol"], "var")
        self.assertIn("ro", by_mp["/"].options)
        self.assertIsNone(by_mp["/"].options["ro"])
        self.assertEqual(by_mp["/var/mnt/btr_pool"].options["subvolid"], "5")

    def test_fstab_short_line(self):
        with self.assertRaises(errors.ParseError):
            parsers.parse_fstab("UUID=x /\n")

    def test_findmnt_flattens_children(self):
        m = parsers.parse_findmnt(fixture("findmnt-btrfs.json"))
        targets = [x.target for x in m]
        self.assertIn("/var/mnt/btr_pool", targets)
        self.assertIn("/var/home", targets)
        pool = [x for x in m if x.target == "/var/mnt/btr_pool"][0]
        self.assertEqual(pool.options["subvolid"], "5")
        self.assertEqual(pool.fstype, "btrfs")

    def test_lsblk(self):
        devs = parsers.parse_lsblk(fixture("lsblk.json"))
        luks = [d for d in devs if d["fstype"] == "crypto_LUKS"]
        self.assertEqual([d["uuid"] for d in luks], ["b9b80d18-072c-45b0-b7c7-df942d5f3c1b"])
        inner = [d for d in devs if d["parent"] == "nvme0n1p6"][0]
        self.assertEqual(inner["fstype"], "btrfs")
        self.assertIn("/var/mnt/btr_pool", inner["mountpoints"])
        self.assertNotIn(None, inner["mountpoints"])


class Btrfs(helpers.TestCase):
    def test_subvolume_list_recorded(self):
        # Real output from the development machine (2026-11-15): no nested subvolumes.
        s = parsers.parse_subvolume_list(fixture("btrfs-subvolume-list.txt"))
        self.assertEqual(s[1], parsers.Subvol(257, 1476, 5, "home"))
        self.assertEqual([x.path for x in s[:3]], ["root", "home", "var"])
        snaps = [parsers.parse_snapshot_name(x.path.split("/")[-1]) for x in s if x.path.startswith("_btrbk_snap/")]
        self.assertTrue(snaps)
        self.assertNotIn(None, snaps)
        self.assertEqual(parsers.nested_subvolumes(s, ["home", "var"]), [])

    def test_subvolume_list_synthetic(self):
        s = parsers.parse_subvolume_list(fixture("btrfs-subvolume-list-nested.txt"))
        self.assertEqual(s[1], parsers.Subvol(257, 4023, 5, "home"))
        self.assertEqual(len(s), 8)

    def test_fs_tree_prefix_removed(self):
        s = parsers.parse_subvolume_list("ID 257 gen 9 top level 5 path <FS_TREE>/home\n")
        self.assertEqual(s[0].path, "home")

    def test_subvolume_list_garbage(self):
        with self.assertRaises(errors.ParseError):
            parsers.parse_subvolume_list("ERROR: not a btrfs filesystem\n")

    def test_nested(self):
        s = parsers.parse_subvolume_list(fixture("btrfs-subvolume-list-nested.txt"))
        n = parsers.nested_subvolumes(s, ["home", "var"])
        self.assertEqual(sorted((p, x.path) for p, x in n), [
            ("home", "home/pedro/.cache"),
            ("home", "home/pedro/.local/share/Steam/steamapps/common"),
            ("var", "var/lib/machines"),
        ])

    def test_snapshots_are_not_nested(self):
        s = parsers.parse_subvolume_list(fixture("btrfs-subvolume-list-nested.txt"))
        self.assertFalse([x for p, x in parsers.nested_subvolumes(s, ["home", "var"]) if "_btrbk_snap" in x.path])

    def test_lsattr(self):
        self.assertTrue(parsers.parse_lsattr_nocow(fixture("lsattr-nocow.txt")))
        self.assertFalse(parsers.parse_lsattr_nocow(fixture("lsattr-cow.txt")))
        self.assertFalse(parsers.parse_lsattr_nocow(""))


class BtrfsDu(helpers.TestCase):
    def test_the_exclusive_bytes(self):
        # recorded on the host, 2026-11-20: a savepoint ten minutes old
        self.assertEqual(parsers.parse_btrfs_du(fixture("btrfs-du-savepoint.txt")), 147456)

    def test_no_numbers_is_a_parse_error(self):
        with self.assertRaises(errors.ParseError):
            parsers.parse_btrfs_du("ERROR: not a btrfs filesystem\n")


class SavepointNames(helpers.TestCase):
    def test_a_savepoint_name_parses_with_its_snapshot_name(self):
        # 5.3: btrbk names a savepoint <subvolume>-savepoint.<timestamp>
        parsed = parsers.parse_snapshot_name("home" + parsers.SAVEPOINT_SUFFIX + ".20261120T1200_1")
        self.assertEqual((parsed.subvolume, parsed.counter), ("home-savepoint", 1))


class Btrbk(helpers.TestCase):
    def test_version(self):
        self.assertEqual(parsers.parse_btrbk_version("btrbk command line client, version 0.32.7\n"), (0, 32, 7))

    def test_version_garbage(self):
        with self.assertRaises(errors.ParseError):
            parsers.parse_btrbk_version("hello")

    def test_snapshot_name(self):
        n = parsers.parse_snapshot_name("home.20261114T1557")
        self.assertEqual(n, parsers.SnapshotName("home", datetime.datetime(2026, 11, 14, 15, 57), 0))

    def test_snapshot_name_counter_and_dots(self):
        n = parsers.parse_snapshot_name("my.vol.20261114T1557_2")
        self.assertEqual((n.subvolume, n.counter), ("my.vol", 2))

    def test_not_a_snapshot(self):
        for bad in ("home", "home.2026", "home.20261114", "home.20261340T9999", ".20261114T1557"):
            self.assertIsNone(parsers.parse_snapshot_name(bad), bad)


class Bluetooth(helpers.TestCase):
    def test_list(self):
        self.assertEqual(parsers.parse_bluetoothctl_list(fixture("bluetoothctl-list.txt")), ["B4:0E:DE:96:17:65"])

    def test_none(self):
        self.assertEqual(parsers.parse_bluetoothctl_list("No default controller available\n"), [])


class FuzzTests(fuzz.ModuleRows, helpers.TestCase):
    module = "parsers"

    def test_the_fuzzer_finds_a_reader_that_crashes(self):
        """Not vacuous: a reader that trusts the shape of its JSON is caught."""
        crashes = fuzz.failures(lambda t: json.loads(t)["deployments"][0]["booted"],
                                [helpers.fixture("rpm-ostree-status.json")], 200)
        self.assertTrue(crashes)


if __name__ == "__main__":
    unittest.main()


class SubvolumeShowTests(helpers.TestCase):
    def test_a_subvolume_and_a_received_snapshot_as_recorded(self):
        home = parsers.parse_subvolume_show(helpers.fixture("btrfs-subvolume-show-home.txt"))
        self.assertEqual((home["Name"], home["Subvolume ID"], home["Received UUID"], home["Flags"]), ("home", "257", "-", "-"))
        got = parsers.parse_subvolume_show(helpers.fixture("btrfs-subvolume-show-received.txt"))
        self.assertEqual(got["Received UUID"], "09db5491-29ea-9a4b-be82-1230309b6cc3")
        self.assertEqual((got["Subvolume ID"], got["Flags"]), ("261", "readonly"))

    def test_other_output_is_a_parse_error(self):
        with self.assertRaises(errors.ParseError):
            parsers.parse_subvolume_show("ERROR: not a subvolume\n")


class LockHolderTests(unittest.TestCase):
    def test_the_holders_of_one_path_by_command_and_pid(self):
        # lslocks of the VM, 2026-12-05, while `rpm-ostree kargs` ran and a program held another lock
        out = "rpm-ostree 3273 /sysroot/ostree/lock\nkwin_wayland 3525 /run/user/966/wayland-0.lock\n"
        self.assertEqual(parsers.parse_lock_holders(out, "/sysroot/ostree/lock"), ["rpm-ostree (3273)"])
        self.assertEqual(parsers.parse_lock_holders("", "/sysroot/ostree/lock"), [])
        self.assertEqual(parsers.parse_lock_holders("garbage\n\n x\n", "/sysroot/ostree/lock"), [])
