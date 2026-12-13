"""The formats on the backup disk (spec 4.3, E.2): golden files, as this version writes them, and the readers
reading every format recorded. A change of what is written fails here; E.2 says what such a change may be.

`tests/fixtures/disk-format-2/` is a recording of `produce` (format 1 is no longer read, ADR-0097): the capture bundle
(`capture/`), the marker of the disk, the savepoint labels and `state.json`. It is never written again to make this test
pass, only by a rename of the program (E.10, ADR-0098): a writer that changes it is
a change of the format (E.2), decided as such, and then a new directory is recorded beside them. The inputs of
`produce` are frozen too, in `disk-format-inputs/` (E.15): the recordings of the host stay free to be updated.
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

import helpers
from helpers import FakeRunner
from smartsnap import NAME, bundle, capture, config, context, savepoint, send, snapshot, snapshots, state, target

GOLDEN = os.path.join(helpers.FIXTURES, "disk-format-2")  # what this version writes
INPUTS = os.path.join(helpers.FIXTURES, "disk-format-inputs")
LUKS = "52f41072-4363-4d8e-a64a-02baeebc0c94"
BTRFS = "fb6940c7-716a-4e33-8975-a1384c9c7ae1"
STARTED = "2026-11-15T10:00:00Z"
LABELS = {"20261114T1530": "before the driver update", "20261115T0900": "перед обновлением"}
VERSION = "golden"  # the version string in the manifest is not part of the format

def golden_files(root=GOLDEN):
    """{relative path: bytes} of every file under `root`."""
    found = {}
    for top, _, names in os.walk(root):
        for name in names:
            path = os.path.join(top, name)
            with open(path, "rb") as fh:
                found[os.path.relpath(path, root)] = fh.read()
    return found


def given(name):
    with open(os.path.join(INPUTS, name), encoding="utf-8") as fh:
        return fh.read()


def frozen_machine(world):
    """The machine `produce` captures: the inputs frozen with the golden files, and a few values of the test."""
    for path, name in (("/etc/passwd", "etc-passwd"), ("/etc/group", "etc-group"), ("/etc/fstab", "fstab"),
                       ("/usr/lib/passwd", "usr-lib-passwd"), ("/usr/lib/group", "usr-lib-group")):
        world.put(path, given(name))
    world.put("/etc/crypttab", "luks-b9b80d18 UUID=b9b80d18 none discard\n")
    for name, value in (("sys_vendor", "LENOVO"), ("board_name", "LNVNB161216"), ("product_name", "82B5")):
        world.put("/sys/class/dmi/id/" + name, value + "\n")
    world.mkdir("/var/lib/bluetooth/b4:0e:de:96:17:65")
    world.mkdir("/var/lib/bluetooth/mesh")
    for sub in ("home/pedro/.local/share/Steam/steamapps/common", "home/pedro/.cache", "var/lib/machines"):
        world.mkdir(helpers.POOL + "/" + sub)
    with open(os.path.join(INPUTS, "etc.tar"), "rb") as fh:
        etc_tar = fh.read()  # a real tar of a small /etc (made with capture.etc_tar_command); tar is not atom-restore's
    rules = [
        (["tar"], 0, etc_tar, ""),
        (["ostree", "admin", "config-diff"], 0, given("ostree-config-diff.txt"), ""),
        (["rpm-ostree", "status", "--json"], 0, given("rpm-ostree-status.json"), ""),
        (["rpm-ostree", "kargs"], 0, given("rpm-ostree-kargs.txt"), ""),
        (["btrfs", "subvolume", "list"], 0, given("btrfs-subvolume-list-nested.txt"), ""),
        (["lsattr", "-d", helpers.POOL + "/home/pedro/.local/share/Steam/steamapps/common"], 0, given("lsattr-nocow.txt"), ""),
        (["lsattr", "-d"], 0, given("lsattr-cow.txt"), ""),
        (["flatpak", "list", "--system"], 0, given("flatpak-system.txt"), ""),
        (["runuser", "-u", "pedro", "--", "env"], 0, "", ""),
        (["flatpak", "list", "--user"], 0, "", ""),
        (["bluetoothctl", "list"], 0, given("bluetoothctl-list.txt"), ""),
        (["selinuxenabled"], 0, "", ""),
        (["semanage", "export"], 0, given("semanage-export.txt"), ""),
    ]
    return world.make_ctx(FakeRunner(rules), config.Config(user="pedro"))


def produce(world, dest):
    """Write every file of the format with the real writers, from the frozen inputs, into `dest`."""
    ctx = frozen_machine(world)
    with mock.patch.object(capture, "__version__", VERSION):
        capture.write_bundle(capture.collect_bundle(ctx), os.path.join(dest, "capture"))
    with open(os.path.join(dest, target.MARKER), "w", encoding="utf-8") as fh:
        fh.write(target.marker_text(ctx, LUKS, BTRFS, "usb-red"))
    savepoint.write_labels(ctx, LABELS)
    disk = config.Target(LUKS, BTRFS, "usb-red")
    with mock.patch.object(context, "fs_usage", return_value={"used_bytes": 1000, "free_bytes": 9000}):
        snapshot.record_local(ctx, STARTED, "written", 1)
    sent = send.Sent(full=0, incremental=2, deleted=2, usage={"used_bytes": 5000, "free_bytes": 95000},
                     savepoints=["home-savepoint.20261114T1530"])
    send.record_target(ctx, disk, STARTED, None, sent)
    for rel, src in (("savepoints.json", snapshots.SAVEPOINTS_PATH), ("state.json", state.STATE_PATH)):
        shutil.move(ctx.host.path(src), os.path.join(dest, rel))
    os.makedirs(os.path.join(dest, target.TOOL_DIR))
    send.put_manifests(ctx, dest)  # the recipe a person runs (ADR-0088); no savepoint on this disk


class Writers(helpers.World):
    def test_this_version_writes_the_newest_golden_files_byte_for_byte(self):
        with tempfile.TemporaryDirectory() as dest:
            produce(self, dest)
            written = golden_files(dest)
        expected = golden_files()
        self.assertEqual(sorted(written), sorted(expected))
        for rel in sorted(expected):
            self.assertEqual(written[rel], expected[rel], "%s differs from its golden file (E.2)" % rel)

    def test_the_numbers_are_those_of_the_golden_files(self):
        """ADR-0087: one number per file; the writer writes the number its golden file has."""
        files = golden_files()
        manifest = json.loads(files[os.path.join("capture", "manifest.json")])
        self.assertEqual((capture.BUNDLE_FORMAT, manifest["format"]), (bundle.FORMAT, 2))
        self.assertEqual(json.loads(files["state.json"])["format"], state.STATE_FORMAT)
        self.assertEqual(json.loads(files["savepoints.json"])["format"], snapshots.LABELS_FORMAT)
        self.assertEqual(json.loads(files[target.MARKER])["format"], target.MARKER_FORMAT)
        self.assertEqual(sorted(bundle.READ_FORMATS), [2])


class Frozen(helpers.TestCase):
    """ADR-0034: a golden file is never changed or removed after the commit that added it; a new format number records
    a new directory instead (E.2). The hook tests the working tree, so a change fails before it is committed."""

    def git(self, *argv):
        try:
            return subprocess.run(["git", "-C", helpers.ROOT] + list(argv), capture_output=True, text=True,
                                  check=True).stdout
        except (OSError, subprocess.CalledProcessError) as exc:
            self.skipTest("no git history to check: %s" % exc)

    def test_every_golden_file_is_as_it_was_added(self):
        """ADR-0098: counted from the last commit that set `NAME`, since a rename records the files again (E.10)."""
        if self.git("rev-parse", "--show-prefix").strip():
            self.skipTest("a copy of the tree inside the work tree (tools/measure.py mutants): git knows no file of it")
        golden = os.path.join(os.path.relpath(helpers.FIXTURES, helpers.ROOT), "disk-format-*")
        init = os.path.relpath(os.path.join(helpers.SRC, "smartsnap", "__init__.py"), helpers.ROOT)
        line = 'NAME = "%s"' % NAME
        if line not in self.git("show", "HEAD:" + init).splitlines():
            return  # the commit of a rename is being made: the new recording is not in the history yet
        renamed = self.git("log", "-n1", "--format=%H", "-G", "^NAME = ", "--", init).strip()
        self.assertTrue(renamed)
        self.assertTrue(self.git("ls-files", "--", golden))
        # a new directory of a new format may be added; what exists may not change
        self.assertEqual(self.git("diff", "HEAD", "--name-only", "--diff-filter=MDRT", "--", golden),
                         "", "golden files changed or removed in the working tree (ADR-0034)")
        self.assertEqual(self.git("log", "--diff-filter=MDRT", "--name-status", "--format=", renamed + "..HEAD", "--", golden),
                         "", "golden files changed or removed after the commit that added them (ADR-0034)")


class Readers(helpers.World):
    """What reads the disk after years reads the golden files of every format recorded."""

    FORMATS = (GOLDEN,)

    def put_bundle(self, golden):
        home = "/snap/home.20261115T1000"
        for rel, data in golden_files(os.path.join(golden, "capture")).items():
            self.put(os.path.join(home, bundle.BUNDLE_IN_HOME, rel), data)
        return bundle.open_bundle(self.make_ctx(FakeRunner([])), home)

    def test_the_bundle_is_verified_and_read(self):
        from smartsnap import restore_etc
        for golden in self.FORMATS:
            with self.subTest(golden=os.path.basename(golden)):
                b = self.put_bundle(golden)
                self.assertEqual(b.read_json(bundle.IMAGE)["reference"],
                                 "ostree-image-signed:docker://ghcr.io/ublue-os/bazzite-nvidia-open:stable")
                self.assertEqual(b.read_json(bundle.MACHINE)["user"]["name"], "pedro")
                self.assertEqual(b.warnings, ["DMI field product_uuid not readable"])
                with open(os.path.join(golden, "capture", "etc.tar"), "rb") as fh:
                    files = restore_etc.read_tar(fh)
                self.assertEqual(files["hostname"].data, b"golden\n")
                self.assertEqual(files["localtime"].kind, "symlink")

    def test_the_files_of_m13_are_found_by_the_names_their_readers_use(self):
        """F3 of the review of M17: a reader that names a file of the bundle otherwise than the writer would take a
        bundle of format 2 for an older one; here each reads its file of the golden bundle."""
        from smartsnap import parsers, restore_etc, restore_selinux
        b = self.put_bundle(GOLDEN)
        self.assertTrue(b.read_json(bundle.DIFFERENCES)["rules"])
        self.assertTrue(b.has(restore_etc.DEFAULT_SUMS))
        self.assertIsInstance(b.read_json(restore_etc.DEFAULT_SUMS), dict)
        self.assertTrue(b.has(restore_selinux.FILE))
        self.assertTrue(parsers.parse_semanage_export(b.read_text(restore_selinux.FILE)))

    def test_the_marker_names_the_disk(self):
        for golden in self.FORMATS:
            with self.subTest(golden=os.path.basename(golden)), \
                    open(os.path.join(golden, target.MARKER), encoding="utf-8") as fh:
                self.assertEqual(target.parse_marker(fh.read(), "the disk"), target.Marker(LUKS, BTRFS, "usb-red"))

    def test_the_labels_are_read(self):
        for golden in self.FORMATS:
            with self.subTest(golden=os.path.basename(golden)):
                self.put("/disk/atom-restore/savepoints.json", golden_files(golden)["savepoints.json"])
                self.assertEqual(snapshots.read_labels(self.make_ctx(FakeRunner([])), "/disk/atom-restore/savepoints.json"),
                                 LABELS)

    def test_labels_of_another_format_are_not_shown(self):
        for text in ('{"version": 2, "savepoints": {"20261114T1530": "x"}}',
                     '{"format": 3, "savepoints": {"20261114T1530": "x"}}'):
            self.put("/disk/savepoints.json", text)
            self.assertEqual(snapshots.read_labels(self.make_ctx(FakeRunner([])), "/disk/savepoints.json"), {})

    def test_the_state_is_read_as_written(self):
        for golden in self.FORMATS:
            with self.subTest(golden=os.path.basename(golden)):
                path = self.path("/state.json")
                with open(path, "wb") as fh:
                    fh.write(golden_files(golden)["state.json"])
                got = state.load_state(path)
                self.assertEqual(got["format"], state.STATE_FORMAT)
                self.assertEqual(got["local"]["last_success"], STARTED)
                self.assertEqual(got["targets"][LUKS]["last_success"], STARTED)
                self.assertEqual(got["targets"][LUKS]["savepoints"], ["home-savepoint.20261114T1530"])


if __name__ == "__main__":
    unittest.main()
