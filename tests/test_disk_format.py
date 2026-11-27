"""The formats on the backup disk (spec 4.3, E.2): golden files of format 1, as this version writes them, and the
readers reading them. A change of what is written fails here; E.2 says what such a change may be.

`tests/fixtures/disk-format-1/` is a recording of `produce` below, made once when the files were introduced
(2026-11-26): the capture bundle (`capture/`), the marker of the disk, the savepoint labels and `state.json`. It is
never written again to make this test pass: a writer that changes it is a change of the format (E.2), decided as
such, and then a new directory `disk-format-<n>` is recorded beside it and the readers are tested on both.
"""
import os
import subprocess
import tempfile
import unittest
from unittest import mock

import helpers
from helpers import FakeRunner, capture_rules, recorded_ctx
from smartsnap import bundle, capture, config, context, savepoint, send, snapshot, snapshots, state, target

GOLDEN = os.path.join(helpers.FIXTURES, "disk-format-1")
LUKS = "52f41072-4363-4d8e-a64a-02baeebc0c94"
BTRFS = "fb6940c7-716a-4e33-8975-a1384c9c7ae1"
STARTED = "2026-11-15T10:00:00Z"
LABELS = {"20261114T1530": "before the driver update", "20261115T0900": "перед обновлением"}
VERSION = "golden"  # the version string in the manifest is not part of the format

# ADR-0059: while M13 runs (its folder of a change exists), the bundle it changes is not compared byte for byte: its
# manifest may differ and files may be added under capture/. Moving the folder to history/ makes the test strict again.
M13_CHANGE = os.path.join(helpers.ROOT, "spec", "changes", "m13-list-of-differences")
M13_MAY_DIFFER = {os.path.join("capture", "manifest.json")}
M13_MAY_ADD = "capture" + os.sep


def m13_in_progress():
    return os.path.isdir(M13_CHANGE)


def golden_files(root=GOLDEN):
    """{relative path: bytes} of every file under `root`."""
    found = {}
    for top, _, names in os.walk(root):
        for name in names:
            path = os.path.join(top, name)
            with open(path, "rb") as fh:
                found[os.path.relpath(path, root)] = fh.read()
    return found


def produce(world, dest):
    """Write every file of the format with the real writers, from fixed inputs, into `dest`."""
    with open(os.path.join(GOLDEN, "capture", "etc.tar"), "rb") as fh:
        etc_tar = fh.read()  # a real tar of a small /etc (made with capture.etc_tar_command); tar is not smartsnap's
    ctx = recorded_ctx(world, FakeRunner(capture_rules(tar=(0, etc_tar, ""))))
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
        os.replace(ctx.host.path(src), os.path.join(dest, rel))


class Writers(helpers.World):
    def test_this_version_writes_format_1_byte_for_byte(self):
        with tempfile.TemporaryDirectory() as dest:
            produce(self, dest)
            written = golden_files(dest)
        expected = golden_files()
        if m13_in_progress():
            added = set(written) - set(expected)
            self.assertEqual({rel for rel in added if not rel.startswith(M13_MAY_ADD)}, set())
            written = {rel: data for rel, data in written.items() if rel not in added}
            expected = {rel: data for rel, data in expected.items() if rel not in M13_MAY_DIFFER}
            written = {rel: data for rel, data in written.items() if rel not in M13_MAY_DIFFER}
        self.assertEqual(sorted(written), sorted(expected))
        for rel in sorted(expected):
            self.assertEqual(written[rel], expected[rel], "%s differs from the golden file of format 1 (E.2)" % rel)

    def test_the_allowance_of_m13_names_only_the_bundle(self):
        """ADR-0059: the allowance is narrow; nothing outside capture/ may differ, and it ends with the folder of M13."""
        self.assertEqual({rel for rel in M13_MAY_DIFFER if not rel.startswith(M13_MAY_ADD)}, set())
        self.assertTrue(os.path.isfile(os.path.join(M13_CHANGE, "tasks.md")) or not m13_in_progress())

    def test_the_format_numbers_are_one_and_the_same_in_writer_and_reader(self):
        self.assertEqual({capture.BUNDLE_FORMAT, bundle.FORMAT, target.MARKER_FORMAT, state.STATE_VERSION,
                          snapshots.LABELS_VERSION}, {1})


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
        fixtures = os.path.relpath(helpers.FIXTURES, helpers.ROOT)
        tracked = [p for p in self.git("ls-files", "--", fixtures).splitlines()
                   if os.path.relpath(p, fixtures).startswith("disk-format-")]
        self.assertTrue(tracked)
        changed = [p for p in tracked if len(self.git("log", "--format=%h", "--", p).split()) > 1]
        self.assertEqual(changed, [], "golden files changed after the commit that added them (ADR-0034)")
        # a new directory of a new format may be added; what exists may not change
        self.assertEqual(self.git("diff", "HEAD", "--name-only", "--diff-filter=MDRT", "--", os.path.join(fixtures, "disk-format-*")),
                         "", "golden files changed or removed in the working tree (ADR-0034)")
        removed = [line[2:].strip() for line in self.git("log", "--diff-filter=D", "--name-status", "--format=",
                                                         "--", os.path.join(fixtures, "disk-format-*")).splitlines()]
        self.assertEqual(removed, [])


class Readers(helpers.World):
    """What reads the disk after years reads the golden files."""

    def test_the_bundle_is_verified_and_read(self):
        home = "/snap/home.20261115T1000"
        for rel, data in golden_files(os.path.join(GOLDEN, "capture")).items():
            self.put(os.path.join(home, bundle.BUNDLE_IN_HOME, rel), data)
        b = bundle.open_bundle(self.make_ctx(FakeRunner([])), home)
        self.assertEqual(b.read_json("image.json")["reference"],
                         "ostree-image-signed:docker://ghcr.io/ublue-os/bazzite-nvidia-open:stable")
        self.assertEqual(b.read_json("machine.json")["user"]["name"], "pedro")
        self.assertEqual(b.warnings, ["DMI field product_uuid not readable"])
        from smartsnap import restore_etc
        with open(os.path.join(GOLDEN, "capture", "etc.tar"), "rb") as fh:
            files = restore_etc.read_tar(fh)
        self.assertEqual(files["hostname"].data, b"golden\n")
        self.assertEqual(files["localtime"].kind, "symlink")

    def test_the_marker_names_the_disk(self):
        with open(os.path.join(GOLDEN, target.MARKER), encoding="utf-8") as fh:
            self.assertEqual(target.parse_marker(fh.read(), "the disk"), target.Marker(LUKS, BTRFS, "usb-red"))

    def test_the_labels_are_read(self):
        self.put("/disk/smartsnap/savepoints.json", golden_files()["savepoints.json"])
        self.assertEqual(snapshots.read_labels(self.make_ctx(FakeRunner([])), "/disk/smartsnap/savepoints.json"), LABELS)

    def test_labels_of_another_version_are_not_shown(self):
        self.put("/disk/savepoints.json", '{"version": 2, "savepoints": {"20261114T1530": "x"}}')
        self.assertEqual(snapshots.read_labels(self.make_ctx(FakeRunner([])), "/disk/savepoints.json"), {})

    def test_the_state_is_read_as_written(self):
        path = self.path("/state.json")
        with open(path, "wb") as fh:
            fh.write(golden_files()["state.json"])
        got = state.load_state(path)
        self.assertEqual(got["local"]["last_success"], STARTED)
        self.assertEqual(got["targets"][LUKS]["last_success"], STARTED)
        self.assertEqual(got["targets"][LUKS]["savepoints"], ["home-savepoint.20261114T1530"])


if __name__ == "__main__":
    unittest.main()
