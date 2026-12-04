import datetime
import json
import unittest

import fuzz
import helpers
from helpers import FakeRunner
from smartsnap import cli, errors, snapshots

POOL = "/var/mnt/btr_pool"
LOCAL_DIR = POOL + "/_btrbk_snap"
DISK = "/mnt/disk"


def dt(text):
    return datetime.datetime.strptime(text, "%Y%m%dT%H%M")


class SnapWorld(helpers.World):
    """The files of a machine that has local snapshots and, mounted by hand, a backup disk."""

    def setUp(self):
        super().setUp()
        self.config_path = self.path("/etc/atom-restore/config.json")

    def ctx(self, euid=0):
        return self.make_ctx(FakeRunner([]), None, euid=euid, config_path=self.config_path)

    def snap(self, where, name, files=None):
        self.mkdir(where + "/" + name)
        for rel, text in (files or {}).items():
            self.put("%s/%s/%s" % (where, name, rel), text)

    def machine(self):
        self.snap(LOCAL_DIR, "home.20261114T1557", {"pedro/a.txt": "old"})
        self.snap(LOCAL_DIR, "home.20261116T0123", {"pedro/a.txt": "new"})
        self.snap(LOCAL_DIR, "var.20261116T0123", {"lib/x": "x"})

    def disk(self):
        self.snap(DISK + "/bazzite_home", "home.20261115T0002", {"pedro/a.txt": "mid"})
        self.snap(DISK + "/bazzite_var", "var.20261115T0002", {"lib/x": "mid"})
        self.mkdir(DISK + "/atom-restore")


class DiscoveryTests(SnapWorld):
    def test_local_snapshots_by_time_and_what_is_not_a_snapshot_is_ignored(self):
        self.machine()
        self.mkdir(LOCAL_DIR + "/not-a-snapshot")
        self.mkdir(LOCAL_DIR + "/home.2026")
        self.put(LOCAL_DIR + "/home.20261117T0000", "a file, not a subvolume")
        found = snapshots.find_snapshots(self.ctx(), None, None)
        self.assertEqual([(s.name, s.location) for s in found], [
            ("home.20261114T1557", "local"), ("home.20261116T0123", "local"), ("var.20261116T0123", "local")])
        self.assertEqual(found[0].taken, dt("20261114T1557"))
        self.assertEqual(found[0].path, LOCAL_DIR + "/home.20261114T1557")  # the path as the program knows it

    def test_the_pool_comes_from_the_configuration_when_there_is_one(self):
        self.put("/etc/atom-restore/config.json", helpers.config_json(pool="/srv/pool", snapshot_dir="snaps"))
        self.snap("/srv/pool/snaps", "home.20261114T1557")
        self.assertEqual([s.name for s in snapshots.find_snapshots(self.ctx(), None, None)], ["home.20261114T1557"])

    def test_no_snapshots_is_an_empty_list(self):
        self.assertEqual(snapshots.find_snapshots(self.ctx(), None, None), [])

    def test_a_disk_opened_by_hand(self):
        self.disk()
        found = snapshots.find_snapshots(self.ctx(), DISK, None)
        self.assertEqual([(s.name, s.location) for s in found], [("home.20261115T0002", "target"), ("var.20261115T0002", "target")])

    def test_with_a_disk_the_configuration_is_never_read_and_the_local_pool_is_not_looked_at(self):
        self.disk()
        self.machine()
        self.put("/etc/atom-restore/config.toml", "this is = = not toml\n")  # on a Python without tomllib this would fail
        found = snapshots.find_snapshots(self.ctx(), DISK, None)
        self.assertEqual({s.location for s in found}, {"target"})

    def test_from_local_wins_over_a_disk(self):
        self.disk()
        self.machine()
        found = snapshots.find_snapshots(self.ctx(), DISK, "local")
        self.assertEqual({s.location for s in found}, {"local"})

    def test_from_target_needs_the_disk(self):
        with self.assertRaises(errors.PreconditionError) as cm:
            snapshots.find_snapshots(self.ctx(), None, "target")
        self.assertIn("--backup-root", str(cm.exception))

    def test_a_backup_root_that_is_not_a_directory(self):
        with self.assertRaises(errors.PreconditionError) as cm:
            snapshots.find_snapshots(self.ctx(), "/mnt/nothing", None)
        self.assertIn("/mnt/nothing is not a directory", str(cm.exception))


class ImageTests(SnapWorld):
    IMAGE = ".atom-restore/capture/image.json"
    NVIDIA = "ostree-image-signed:docker://ghcr.io/ublue-os/bazzite-nvidia-open:stable"  # rpm-ostree-status.json

    def images(self):
        return snapshots.images(self.ctx(), snapshots.find_snapshots(self.ctx(), None, None))

    def test_the_image_of_the_bundle_in_a_home_snapshot_and_its_var_partner(self):
        self.snap(LOCAL_DIR, "home.20261116T0123", {self.IMAGE: json.dumps({"reference": self.NVIDIA,
                                                                              "version": "44.20261012.1"})})
        self.snap(LOCAL_DIR, "var.20261116T0123")
        self.assertEqual(self.images(), {dt("20261116T0123"): ("ghcr.io/ublue-os/bazzite-nvidia-open", "44.20261012.1")})

    def test_each_snapshot_says_its_own_image(self):
        """ADR-0039: one directory holds the snapshots of every image the system booted (here a rebase to Aurora)."""
        self.snap(LOCAL_DIR, "home.20261115T0002", {self.IMAGE: json.dumps({"reference": self.NVIDIA, "version": "44.1"})})
        self.snap(LOCAL_DIR, "home.20261116T0123", {self.IMAGE: json.dumps(
            {"reference": "ostree-image-signed:docker://ghcr.io/ublue-os/aurora:stable", "version": "44.2"})})
        self.assertEqual(sorted(self.images().values()),
                         [("ghcr.io/ublue-os/aurora", "44.2"), ("ghcr.io/ublue-os/bazzite-nvidia-open", "44.1")])

    def test_a_snapshot_without_a_bundle_or_with_a_broken_one_has_no_image(self):
        self.snap(LOCAL_DIR, "home.20261114T1557")
        self.snap(LOCAL_DIR, "home.20261115T0002", {self.IMAGE: "not json"})
        self.snap(LOCAL_DIR, "home.20261116T0123", {self.IMAGE: json.dumps({"version": 5, "reference": 7})})
        self.snap(LOCAL_DIR, "home.20261117T0000", {self.IMAGE: json.dumps(["a list"])})
        self.assertEqual(self.images(), {})

    def test_a_part_that_is_missing_is_none(self):
        self.snap(LOCAL_DIR, "home.20261116T0123", {self.IMAGE: json.dumps({"version": "44.1"})})
        self.assertEqual(self.images(), {dt("20261116T0123"): (None, "44.1")})


class DateTests(unittest.TestCase):
    def test_the_forms(self):
        self.assertEqual(snapshots.parse_date("2026-11-14 15:30"), dt("20261114T1530"))
        self.assertEqual(snapshots.parse_date("2026-11-14T15:30"), dt("20261114T1530"))
        self.assertEqual(snapshots.parse_date("20261114T1530"), dt("20261114T1530"))

    def test_a_day_alone_is_the_end_of_that_day(self):
        self.assertEqual(snapshots.parse_date("2026-11-14"), datetime.datetime(2026, 11, 14, 23, 59, 59))

    def test_anything_else_is_refused(self):
        for bad in ("yesterday", "2026-13-01", "14.11.2026", ""):
            with self.assertRaises(errors.Failure, msg=bad):
                snapshots.parse_date(bad)


class ChooseTests(unittest.TestCase):
    def snaps(self, *specs):
        return [snapshots.Snapshot(sv, dt(t), n, "%s.%s" % (sv, t), loc, "/p/%s.%s-%s" % (sv, t, loc)) for sv, t, n, loc in specs]

    def test_the_newest_when_no_date_is_given(self):
        s = self.snaps(("home", "20261114T1557", 0, "local"), ("home", "20261116T0123", 0, "local"), ("var", "20261117T0000", 0, "local"))
        self.assertEqual(snapshots.choose_snapshot(s, "home", None).name, "home.20261116T0123")

    def test_the_nearest_at_or_before_the_date(self):
        s = self.snaps(("home", "20261114T1557", 0, "local"), ("home", "20261115T0002", 0, "local"), ("home", "20261116T0123", 0, "local"))
        self.assertEqual(snapshots.choose_snapshot(s, "home", dt("20261115T0002")).name, "home.20261115T0002")
        self.assertEqual(snapshots.choose_snapshot(s, "home", snapshots.parse_date("2026-11-15")).name, "home.20261115T0002")
        self.assertEqual(snapshots.choose_snapshot(s, "home", dt("20261115T0001")).name, "home.20261114T1557")

    def test_a_date_before_the_first_snapshot_says_how_far_back_they_go(self):
        s = self.snaps(("home", "20261114T1557", 0, "local"))
        with self.assertRaises(errors.Failure) as cm:
            snapshots.choose_snapshot(s, "home", dt("20261001T0000"))
        self.assertIn("the oldest is from 2026-11-14 15:57", str(cm.exception))

    def test_no_snapshot_of_the_subvolume_at_all(self):
        with self.assertRaises(errors.Failure) as cm:
            snapshots.choose_snapshot(self.snaps(("var", "20261114T1557", 0, "local")), "home", None)
        self.assertIn("no snapshot of home", str(cm.exception))

    def test_a_second_snapshot_in_the_same_minute_is_newer(self):
        s = self.snaps(("home", "20261114T1557", 0, "local"), ("home", "20261114T1557", 2, "local"), ("home", "20261114T1557", 1, "local"))
        self.assertEqual(snapshots.choose_snapshot(s, "home", None).counter, 2)

    def test_at_the_same_moment_the_local_copy_is_preferred(self):
        s = self.snaps(("home", "20261114T1557", 0, "target"), ("home", "20261114T1557", 0, "local"))
        self.assertEqual(snapshots.choose_snapshot(s, "home", None).location, "local")


class ResolvePathTests(unittest.TestCase):
    def test_home_is_var_home(self):
        for path in ("/home/pedro/Documents/a.txt", "/var/home/pedro/Documents/a.txt"):
            self.assertEqual(snapshots.resolve_path(path), ("home", "pedro/Documents/a.txt", "/var/home/pedro/Documents/a.txt"), path)

    def test_the_root_of_a_subvolume_has_an_empty_path_inside(self):
        self.assertEqual(snapshots.resolve_path("/home"), ("home", "", "/var/home"))
        self.assertEqual(snapshots.resolve_path("/var"), ("var", "", "/var"))

    def test_the_rest_of_var_is_var(self):
        self.assertEqual(snapshots.resolve_path("/var/lib/flatpak/app"), ("var", "lib/flatpak/app", "/var/lib/flatpak/app"))
        self.assertEqual(snapshots.resolve_path("/var/homework/x"), ("var", "homework/x", "/var/homework/x"))  # not under /var/home

    def test_dots_are_resolved_and_anything_outside_is_refused(self):
        self.assertEqual(snapshots.resolve_path("/home/pedro/../pedro/a")[1], "pedro/a")
        for path in ("/etc/fstab", "/usr/bin/x", "/homes/x", "/"):
            with self.assertRaises(errors.Failure, msg=path):
                snapshots.resolve_path(path)


class ListCommandTests(SnapWorld):
    def run_list(self, *argv):
        args = cli.build_parser().parse_args(["list"] + list(argv))
        return helpers.call(snapshots.cmd_list, self.ctx(), args)

    def test_a_table_with_the_image_its_version_and_the_location(self):
        self.snap(LOCAL_DIR, "home.20261116T0123", {".atom-restore/capture/image.json": json.dumps(
            {"reference": ImageTests.NVIDIA, "version": "44.1"})})
        self.snap(LOCAL_DIR, "var.20261116T0123")
        result = self.run_list()
        self.assertEqual(result.code, 0)
        lines = result.out.splitlines()
        self.assertEqual(lines[0].split(), ["DATE", "SUBVOLUME", "IMAGE", "VERSION", "LOCATION", "KIND"])
        # the table gives the last part of the name, --json the whole (E.17); the var partner takes both
        self.assertEqual(lines[1].split(), ["2026-11-16", "01:23", "home", "bazzite-nvidia-open", "44.1", "local", "mirror"])
        self.assertEqual(lines[2].split(), ["2026-11-16", "01:23", "var", "bazzite-nvidia-open", "44.1", "local", "mirror"])
        self.assertEqual(lines[0].index("VERSION"), lines[1].index("44.1"))  # the column is as wide as the longest name

    def test_a_missing_image_is_a_dash(self):
        self.snap(LOCAL_DIR, "home.20261116T0123")
        self.assertEqual(self.run_list().out.splitlines()[1].split()[-4:], ["-", "-", "local", "mirror"])

    def test_savepoints_are_marked_with_their_name_and_label(self):
        # 5.9, 6: a savepoint is listed like any snapshot, under its subvolume, and says what it is
        self.snap(LOCAL_DIR, "home-savepoint.20261118T0800")
        self.put("/var/lib/atom-restore/savepoints.json", json.dumps({"format": 2, "savepoints": {"20261118T0800": "before the update"}}))
        line = self.run_list().out.splitlines()[1]
        self.assertEqual(line.split()[:6], ["2026-11-18", "08:00", "home", "-", "-", "local"])
        self.assertTrue(line.endswith('savepoint 20261118T0800 "before the update"'), line)

    def test_on_a_disk_the_labels_come_from_its_copy(self):
        self.snap(DISK + "/bazzite_var", "var-savepoint.20261118T0800")
        self.put(DISK + "/atom-restore/savepoints.json", json.dumps({"format": 2, "savepoints": {"20261118T0800": "on disk"}}))
        self.put("/var/lib/atom-restore/savepoints.json", json.dumps({"format": 2, "savepoints": {"20261118T0800": "here"}}))
        rows = json.loads(self.run_list("--backup-root", DISK, "--json").out)
        self.assertEqual([(r["subvolume"], r["kind"], r["label"]) for r in rows], [("var", "savepoint", "on disk")])

    def test_a_damaged_label_file_only_loses_the_labels(self):
        self.snap(LOCAL_DIR, "home-savepoint.20261118T0800")
        self.put("/var/lib/atom-restore/savepoints.json", "{not json")
        rows = json.loads(self.run_list("--json").out)
        self.assertEqual([(r["kind"], r["label"]) for r in rows], [("savepoint", None)])

    def test_json(self):
        self.disk()
        result = self.run_list("--backup-root", DISK, "--json")
        rows = json.loads(result.out)
        self.assertEqual([(r["date"], r["subvolume"], r["location"], r["image"], r["image_version"]) for r in rows],
                         [("2026-11-15T00:02", "home", "target", None, None), ("2026-11-15T00:02", "var", "target", None, None)])
        self.assertEqual(rows[0]["path"], DISK + "/bazzite_home/home.20261115T0002")

    def test_nothing_found(self):
        self.assertEqual(self.run_list().out.strip(), "no snapshots found")
        self.assertEqual(json.loads(self.run_list("--json").out), [])

    def test_the_profile_is_the_portable_one(self):
        self.assertIs(cli.build_parser().parse_args(["list"]).profile, cli.PORTABLE)


class FuzzTests(fuzz.ModuleRows, helpers.TestCase):
    module = "snapshots"


if __name__ == "__main__":
    unittest.main()
