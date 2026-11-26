"""Round trips of what smartsnap writes and reads back, and structured inputs for the readers of JSON and tar
(ADR-0014; the fuzzer of E.15 breaks real output, these generate whole documents of the right shape and any values).
"""
import datetime
import io
import json
import logging
import tarfile
import unittest

try:
    from hypothesis import given, strategies as st
except ImportError:
    raise unittest.SkipTest("Hypothesis is not installed (the virtual environment of development, 4.3)")

import helpers
from helpers import FakeRunner
from smartsnap import check, config, config_edit, errors, parsers, restore_etc, savepoint, snapshots, state, status, target

LUKS = "52f41072-4363-4d8e-a64a-02baeebc0c94"
DISK = config.Target(LUKS, "fb6940c7-716a-4e33-8975-a1384c9c7ae1", "usb-red")
uuids = st.uuids().map(str)
line_text = st.text(st.characters(blacklist_categories=("Cs", "Cc")), max_size=40)
json_values = st.recursive(st.none() | st.booleans() | st.integers() | st.floats(allow_nan=False) | line_text,
                           lambda inner: st.lists(inner, max_size=3) | st.dictionaries(line_text, inner, max_size=3),
                           max_leaves=10)


def world():
    """A machine of its own for one example (the loader does not collect this class)."""
    class W(helpers.Machine):
        def runTest(self):
            pass
    w = W()
    w.setUp()
    return w


class RoundTrips(helpers.TestCase):
    @given(uuids, uuids, line_text)
    def test_the_marker_reads_back_what_was_written(self, luks, btrfs, name):
        w = world()
        try:
            text = target.marker_text(w.make_ctx(FakeRunner([])), luks.upper(), btrfs, name)
            self.assertEqual(target.parse_marker(text, "the disk"), target.Marker(luks.lower(), btrfs.lower(), name))
        finally:
            w.doCleanups()

    @given(st.from_regex(r"\A[a-z][a-z0-9_-]{0,15}\Z"),
           st.datetimes(datetime.datetime(2000, 1, 1), datetime.datetime(2099, 12, 31)).map(lambda d: d.replace(second=0, microsecond=0)),
           st.integers(0, 99))
    def test_a_snapshot_name_reads_back_its_parts(self, subvolume, when, counter):
        name = "%s.%s%s" % (subvolume, when.strftime("%Y%m%dT%H%M"), "_%d" % counter if counter else "")
        self.assertEqual(parsers.parse_snapshot_name(name), parsers.SnapshotName(subvolume, when, counter))

    @given(st.dictionaries(st.from_regex(r"\A\d{8}T\d{4}\Z"),
                           st.text(st.characters(blacklist_categories=("Cs", "Cc")), max_size=savepoint.MAX_LABEL),
                           max_size=5))
    def test_the_savepoint_labels_read_back(self, labels):
        w = world()
        try:
            ctx = w.make_ctx(FakeRunner([]))
            savepoint.write_labels(ctx, labels)
            self.assertEqual(snapshots.read_labels(ctx, snapshots.SAVEPOINTS_PATH), labels)
        finally:
            w.doCleanups()

    @given(st.fixed_dictionaries({}, optional={"user": st.from_regex(r"\A[a-z][a-z0-9]{0,8}\Z"),
                                               "snapshot_dir": st.sampled_from(["_btrbk_snap", "snaps"]),
                                               "subvolumes": st.just(["home", "var"])}),
           st.booleans())
    def test_adding_the_missing_keys_keeps_every_old_value(self, old, comment):
        text = ("# the person's own comment\n" if comment else "") + "".join(
            "%s = %s\n" % (k, json.dumps(v)) for k, v in old.items())
        wanted = {"pool": "/var/mnt/btr_pool", "user": "pedro", "snapshot_dir": "_btrbk_snap"}
        new, added = config_edit.plan_missing_keys(text, wanted, "config.toml")
        self.assertEqual(sorted(added), sorted(set(wanted) - set(old)))
        if new is not None:
            self.assertTrue(new.startswith(text), "the old text stays as it was")
            import tomllib
            parsed = tomllib.loads(new)
            self.assertEqual({k: parsed[k] for k in old}, old)


class StructuredInputs(helpers.TestCase):
    """A reader gets a document of any shape: it gives a result or an error for the person, never another exception."""

    def documents(self):
        entry = st.fixed_dictionaries({}, optional={k: json_values for k in (
            "name", "last_attempt", "last_ok", "last_error", "last_success", "snapshots_sent", "snapshots_full",
            "snapshots_deleted", "warnings", "savepoints", "savepoints_to_remove", "used_bytes", "free_bytes")})
        local = st.fixed_dictionaries({}, optional={k: json_values for k in (
            "last_success", "bundle", "warnings", "pool_used_bytes", "pool_free_bytes")})
        near = st.fixed_dictionaries({"version": st.just(1), "local": local | json_values,
                                      "targets": st.dictionaries(st.just(LUKS) | line_text, entry | json_values, max_size=2)})
        return near | json_values

    @given(st.data())
    def test_check_and_status_read_any_state(self, data):
        doc = data.draw(self.documents(), label="state.json")
        w = world()
        try:
            w.put(state.STATE_PATH, json.dumps(doc))
            runner = FakeRunner([(["systemctl", "is-enabled"], 0, "enabled\n", ""), (["lsblk"], 0, '{"blockdevices": []}', "")])
            ctx = w.make_ctx(runner, config.Config(targets=[DISK]))
            logging.disable(logging.WARNING)  # a state of the wrong shape is set aside with a warning (E.12)
            try:
                check.check_problems(ctx)
                status.render_report(status.build_report(ctx))
            except errors.SmartsnapError:
                pass
            finally:
                logging.disable(logging.NOTSET)
        finally:
            w.doCleanups()

    @given(st.lists(st.tuples(st.from_regex(r"\A[a-z]{1,8}(/[a-z]{1,8}){0,2}\Z"),
                              st.sampled_from(["file", "dir", "symlink"]), st.binary(max_size=64),
                              st.integers(0, 0o7777)), max_size=6, unique_by=lambda m: m[0]))
    def test_read_tar_gives_back_every_member(self, members):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w") as tar:
            for path, kind, data, mode in members:
                info = tarfile.TarInfo("etc/" + path)
                info.mode = mode
                if kind == "file":
                    info.size = len(data)
                    tar.addfile(info, io.BytesIO(data))
                elif kind == "dir":
                    info.type = tarfile.DIRTYPE
                    tar.addfile(info)
                else:
                    info.type, info.linkname = tarfile.SYMTYPE, "target"
                    tar.addfile(info)
        got = restore_etc.read_tar(io.BytesIO(buf.getvalue()))
        self.assertEqual(sorted(got), sorted(m[0] for m in members))
        for path, kind, data, mode in members:
            self.assertEqual((got[path].kind, got[path].mode),
                             (kind, mode))
            if kind == "file":
                self.assertEqual(got[path].data, data)


if __name__ == "__main__":
    unittest.main()
