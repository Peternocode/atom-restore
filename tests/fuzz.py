"""A small fuzzer of the parsers (spec E.15, M7): it starts from recorded output and breaks it the ways a new version of
a tool, a damaged file or a partial read would, then holds the parser to its contract: a result, or a `ParseError`
with a message for the person, never another exception (which `main` would show as a traceback, E.10).

Standard library only and deterministic for a given seed, so `test_parsers` runs a few hundred cases on every run,
and `tools/measure.py fuzz` many more with a new seed each time.
"""
import json
import random

import helpers  # puts src/ on the path; FakeRunner and FIXED_NOW for the readers of files
from smartsnap.errors import ParseError

# Characters that mean something to one parser or another: separators, quotes, brackets, escapes, other scripts.
SPECIAL = [":", "\t", " ", "\n", "\r", "\"", "'", "{", "}", "[", "]", ",", "=", "\\", "\\040", "#", "-", "/", "\x00",
           "é", "ж", "\U0001f600", "﻿"]


def _line_edit(text, rng):
    lines = text.split("\n")
    i = rng.randrange(len(lines))
    choice = rng.randrange(7)
    if choice == 0:
        del lines[i]
    elif choice == 1:
        lines.insert(i, lines[i])
    elif choice == 2:
        j = rng.randrange(len(lines))
        lines[i], lines[j] = lines[j], lines[i]
    elif choice == 3:
        lines[i] = lines[i][:rng.randrange(len(lines[i]) + 1)]
    elif choice == 4:
        lines[i] = " ".join(reversed(lines[i].split()))
    elif choice == 5:
        lines[i] = "".join(rng.choice(SPECIAL) for _ in range(rng.randrange(1, 6)))
    else:
        lines.insert(i, "")
    return "\n".join(lines)


def _char_edit(text, rng):
    if not text:
        return rng.choice(SPECIAL)
    i = rng.randrange(len(text))
    choice = rng.randrange(4)
    if choice == 0:
        return text[:i] + rng.choice(SPECIAL) + text[i + 1:]
    if choice == 1:
        return text[:i] + rng.choice(SPECIAL) + text[i:]
    if choice == 2:
        return text[:i] + text[i + 1:]
    digits = [k for k, c in enumerate(text) if c.isdigit()]
    if not digits:
        return text
    k = rng.choice(digits)
    return text[:k] + rng.choice(["-1", "99999999999999999999", "x", "", "0", "1e9"]) + text[k + 1:]


def _json_edit(value, rng):
    """One change somewhere in a JSON value: a key dropped, a value of another type, a list emptied."""
    if isinstance(value, dict) and value:
        key = rng.choice(sorted(value))
        choice = rng.randrange(3)
        if choice == 0:
            value = dict(value)
            del value[key]
            return value
        if choice == 1:
            return dict(value, **{key: rng.choice([None, 0, "", [], {}, "x", True, -1])})
        return dict(value, **{key: _json_edit(value[key], rng)})
    if isinstance(value, list) and value:
        choice = rng.randrange(3)
        if choice == 0:
            return []
        if choice == 1:
            return value + [rng.choice([None, 0, "", {}, []])]
        i = rng.randrange(len(value))
        return value[:i] + [_json_edit(value[i], rng)] + value[i + 1:]
    return rng.choice([None, 0, "", [], {}, "x", True])


def variants(seed_text, rng):
    """An endless stream of broken versions of `seed_text`; each is one to three edits away from it."""
    try:
        data = json.loads(seed_text)
    except ValueError:
        data = None
    while True:
        roll = rng.random()
        if roll < 0.03:
            yield rng.choice(["", " ", "\n", "\x00", "null", "{}", "[]"])
            continue
        if data is not None and roll < 0.5:
            value = data
            for _ in range(rng.randint(1, 3)):
                value = _json_edit(value, rng)
            yield json.dumps(value)
            continue
        text = seed_text
        for _ in range(rng.randint(1, 3)):
            text = (_line_edit if rng.random() < 0.5 else _char_edit)(text, rng)
        yield text


def failures(parse, seeds, cases, seed=0, allowed=(ParseError,)):
    """The inputs, of `cases` broken versions of the seed texts, on which `parse` raises anything but `allowed`
    (the errors that `main` turns into a message for the person)."""
    rng = random.Random(seed)
    streams = [variants(s, rng) for s in seeds]
    found = []
    for n in range(cases):
        text = next(streams[n % len(streams)])
        try:
            parse(text)
        except allowed:
            pass
        except Exception as exc:  # the contract is broken: anything else is a crash for the person
            found.append((text, exc))
    return found


# --- what is fuzzed: one row per reader of outside data -----------------------------------------------------------

def _fixture(name):
    import os
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", name), encoding="utf-8") as fh:
        return fh.read()


# Seeds that are not recorded output: a configuration and a marker as atom-restore writes them (E.3, E.14).
CONFIG = json.dumps({"format": 1, "pool": "/var/mnt/btr_pool", "snapshot_dir": "_btrbk_snap", "subvolumes": ["home", "var"],
                     "user": "pedro", "mirror": {"target_keep": "1d", "send_every": "daily"},
                     "check": {"max_backup_age_days": 7, "min_free_local_gib": 30},
                     "target": [{"luks_uuid": "52f41072-4363-4d8e-a64a-02baeebc0c94",
                                 "btrfs_uuid": "fb6940c7-716a-4e33-8975-a1384c9c7ae1", "name": "usb-red"}],
                     "exclude": [{"path": "/var/home/pedro/.cache", "nocow": False}]}, indent=2, sort_keys=True)
MARKER = json.dumps({"format": 1, "tool": "atom-restore", "target_id": "52f41072-4363-4d8e-a64a-02baeebc0c94",
                     "luks_uuid": "52f41072-4363-4d8e-a64a-02baeebc0c94",
                     "btrfs_uuid": "fb6940c7-716a-4e33-8975-a1384c9c7ae1", "name": "usb-red", "hostname": "h",
                     "created": "2026-11-16T00:00:00Z"}, indent=2, sort_keys=True)


GOLDEN = "disk-format-2"  # the golden files of the formats on the backup disk (tests/test_disk_format.py)
PROGRESS = json.dumps({"format": 1, "started": "2026-11-15T10:00:00Z", "backup": {"home": "home.20261115T1000",
                       "var": "var.20261115T1000", "disk": "52f41072-4363-4d8e-a64a-02baeebc0c94"},
                       "steps": {"B1": {"done": "2026-11-15T10:01:00Z"}, "B2": {"received": "home.20261115T1000",
                                                                                   "done": "2026-11-15T10:05:00Z"}}},
                      indent=1, sort_keys=True)
NMCONNECTION = "[connection]\nid=home\ntype=wifi\n\n[wifi-security]\nkey-mgmt=wpa-psk\npsk=x\n"


def _golden(name, binary=False):
    import os
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", GOLDEN, name)
    with open(path, "rb") as fh:
        data = fh.read()
    return data.decode("latin-1") if binary else data.decode("utf-8")


class _Scratch:
    """One temporary root per reader that reads a file, not a text: the input is written to `rel`, then read."""

    def __init__(self):
        self.root = None

    def ctx(self, runner=None):
        import os
        import tempfile
        from smartsnap import config, context, runner as runner_mod
        if self.root is None:
            self.root = tempfile.mkdtemp(prefix="atom-restore-fuzz-")
            import atexit
            import shutil
            atexit.register(shutil.rmtree, self.root, True)
        os.makedirs(self.root, exist_ok=True)
        return context.Context(runner or runner_mod.Runner(), context.Host(self.root), config.Config(), 0, {},
                               lambda: helpers.FIXED_NOW, "fuzz")

    def put(self, rel, data):
        import os
        path = os.path.join(self.root, rel.lstrip("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(data if isinstance(data, bytes) else data.encode("utf-8", "surrogatepass"))
        return path


def _quiet(read):
    """A reader that warns through the logger (a damaged state.json is set aside, E.12) without a test seeing it."""
    import logging

    def run(text):
        logging.disable(logging.WARNING)
        try:
            return read(text)
        finally:
            logging.disable(logging.NOTSET)
    return run


def _disk_readers():
    """The readers of what the backup disk and the pool hold (M10 step 3), each on its own scratch root."""
    import io
    import os
    from smartsnap import bundle, config, progress, snapshots, state
    home = "/snap/home.20261115T1000"

    def read_bundle(text):
        scratch = read_bundle.scratch
        ctx = scratch.ctx()
        if not read_bundle.copied:
            for name in ("image.json", "kargs.txt", "machine.json", "etc-diff.txt", "etc.tar", "subvolumes.json",
                         "usr-lib-passwd", "usr-lib-group", "etc-passwd", "etc-group", "fstab", "crypttab",
                         "flatpak-system.txt", "flatpak-user.txt"):
                scratch.put(os.path.join(home, bundle.BUNDLE_IN_HOME, name), _golden("capture/" + name, True).encode("latin-1"))
            read_bundle.copied = True
        scratch.put(os.path.join(home, bundle.BUNDLE_IN_HOME, "manifest.json"), text)
        return bundle.open_bundle(ctx, home)
    read_bundle.scratch, read_bundle.copied = _Scratch(), False

    def on_file(rel, read):
        scratch = _Scratch()

        def run(text):
            ctx = scratch.ctx()
            return read(ctx, scratch.put(rel, text))
        return run

    from smartsnap import blackbox, config as cfgmod, differences, restore_etc
    rows = differences.differences_json(cfgmod.Config(user="pedro"), [{"subvolume": "var", "path": "lib/machines"}],
                                        {("var", "caches and temporary files"): 410 << 20}).decode()
    return {
        "_copied": ("blackbox", on_file("/box/copied.json", lambda ctx, p: blackbox._copied(p)),
                    ['{"run.log": "0f"}']),
        "read_last": ("differences", on_file(differences.LAST, lambda ctx, p: differences.lines(
            differences.read_last(ctx) or [], reasons=True)), [rows]),
        "read_tar": ("restore_etc", lambda t: restore_etc.read_tar(io.BytesIO(t.encode("latin-1", "replace"))),
                     [_golden("capture/etc.tar", True)]),
        "_ini": ("restore_etc", lambda t: restore_etc._ini(t.encode("utf-8", "surrogatepass")), [NMCONNECTION]),
        "open_bundle": ("bundle", read_bundle, [_golden("capture/manifest.json")]),
        "read_labels": ("snapshots", on_file("/disk/savepoints.json", lambda ctx, p: snapshots.read_labels(ctx, "/disk/savepoints.json")),
                        [_golden("savepoints.json")]),
        "load_state": ("state", _quiet(on_file("/state.json", lambda ctx, p: state.load_state(p))),
                       [_golden("state.json")]),
        "Progress.load": ("progress", on_file("/pool/.atom-restore-restore/state.json",
                                              lambda ctx, p: progress.Progress(ctx, "/pool").load()), [PROGRESS]),
        "load_config": ("config", on_file("/config.json", lambda ctx, p: config.load_config(p)), [CONFIG]),
    }


def targets():
    """{name: (module, parse, seed texts, allowed errors)}; the test file of `module` runs its rows (E.15). The name is
    the reader's own (`Class.method` for a method), so that `test_architecture` can tell which readers have a row."""
    from smartsnap import errors, parsers, restore_after, snapshots, target, transfer
    fx = _fixture
    rows = {
        "parse_config_diff": ("parsers", parsers.parse_config_diff, [fx("ostree-config-diff.txt"), fx("fresh-config-diff.txt"),
                                                                     fx("kinoite-config-diff.txt")]),
        "parse_rpm_ostree_status": ("parsers", parsers.parse_rpm_ostree_status,
                                    [fx("rpm-ostree-status.json"), fx("fresh-rpm-ostree-status.json"),
                                     fx("kinoite-rpm-ostree-status.json")]),
        "parse_rpm_ostree_deployments": ("parsers", parsers.parse_rpm_ostree_deployments,
                                         [fx("rpm-ostree-status.json"), fx("fresh-rpm-ostree-status.json")]),
        "parse_lock_holders": ("parsers", lambda text: parsers.parse_lock_holders(text, "/sysroot/ostree/lock"),
                               [fx("rpm-ostree-status.json")]),
        "parse_rpm_ostree_transaction": ("parsers", parsers.parse_rpm_ostree_transaction,
                                         [fx("rpm-ostree-status.json"), fx("fresh-rpm-ostree-status.json")]),
        "parse_would_relabel": ("parsers", parsers.parse_would_relabel, [
            "Would relabel /var/a from x to y\n/var/b not reset as customized by admin to z\n"]),
        "parse_passwd": ("parsers", parsers.parse_passwd, [fx("etc-passwd"), fx("usr-lib-passwd")]),
        "parse_group": ("parsers", parsers.parse_group, [fx("etc-group"), fx("usr-lib-group")]),
        "parse_semanage_export": ("parsers", parsers.parse_semanage_export,
                                  [fx("semanage-export.txt"), fx("fresh-semanage-export.txt")]),
        "parse_account_file": ("parsers", lambda t: [parsers.parse_account_file(t, k) for k in parsers.ACCOUNT_FIELDS],
                               [fx("etc-passwd"), fx("etc-group"), "a:x:524288:65536\n"]),
        "parse_fstab": ("parsers", parsers.parse_fstab, [fx("fstab"), fx("fresh-fstab"), fx("kinoite-fstab")]),
        "parse_findmnt": ("parsers", parsers.parse_findmnt, [fx("findmnt-btrfs.json"), fx("fresh-findmnt-pool.json")]),
        "parse_subvolume_list": ("parsers", parsers.parse_subvolume_list,
                                 [fx("btrfs-subvolume-list.txt"), fx("btrfs-subvolume-list-nested.txt")]),
        "parse_btrbk_summary": ("parsers", parsers.parse_btrbk_summary, [fx("btrbk-summary.txt"), fx("btrbk-resume-first.txt")]),
        "parse_btrfs_du": ("parsers", parsers.parse_btrfs_du, [fx("btrfs-du-savepoint.txt")]),
        "parse_lsblk": ("parsers", parsers.parse_lsblk, [fx("lsblk.json")]),
        "parse_bluetoothctl_list": ("parsers", parsers.parse_bluetoothctl_list, [fx("bluetoothctl-list.txt")]),
        "parse_subvolume_show": ("parsers", parsers.parse_subvolume_show,
                                 [fx("btrfs-subvolume-show-home.txt"), fx("btrfs-subvolume-show-received.txt")]),
        "parse_lsattr_recursive": ("parsers", parsers.parse_lsattr_recursive, [fx("lsattr-cow.txt"), fx("lsattr-nocow.txt")]),
        "parse_marker": ("target", lambda t: target.parse_marker(t, "the disk"), [MARKER]),
        "parse_flatpak_list": ("restore_after", restore_after.parse_flatpak_list,
                               [fx("flatpak-system.txt"), fx("flatpak-user.txt")]),
        "parse_date": ("snapshots", snapshots.parse_date, ["2026-11-14", "2026-11-14 15:30", "20261114T1530"]),
        "parse_snapshot_name": ("parsers", parsers.parse_snapshot_name,
                                ["home.20261115T1000", "home-savepoint.20261114T1530_2", "var.20261115T1000"]),
        "parse_btrbk_version": ("parsers", parsers.parse_btrbk_version, ["btrbk command line client, version 0.32.7\n"]),
        "parse_lsattr_nocow": ("parsers", parsers.parse_lsattr_nocow, [fx("lsattr-cow.txt"), fx("lsattr-nocow.txt")]),
        "parse_io": ("transfer", transfer.parse_io, [fx("proc-io.txt")]),
        "parse_stat_ppid": ("transfer", transfer.parse_stat_ppid, [fx("proc-stat.txt"), "1 (a b) c) S 77 1 1 0"]),
        "parse_mount_options": ("parsers", parsers.parse_mount_options,
                                ["subvol=home,compress=zstd:1,x-systemd.device-timeout=0", "rw,noatime,subvolid=5"]),
    }
    rows.update(_disk_readers())
    allowed = {"parsers": (ParseError,)}
    return {name: (module, parse, seeds, allowed.get(module, (errors.ProgramError,)))
            for name, (module, parse, seeds) in rows.items()}


# Readers of outside data that have no row, and why (M10, ADR-0011): `test_architecture` finds every function named
# parse_*/read_* or calling json.loads, tarfile.open, tomllib or configparser, and fails on one that is in neither.
EXEMPT = {
    "history._cursor": "answers None on any error, and such a line is not taken",
    "__init__.build_label": "answers \"build unknown\" on any error; only printed",
    "install.plan_config": "reads the keys of the config.json that `main` already loaded and validated (ctx.cfg)",
    "bundle.Bundle.read_bytes": "returns the bytes of a file that open_bundle verified; parses nothing",
    "bundle.Bundle.read_text": "returns the text of a file that open_bundle verified; parses nothing",
    "bundle.Bundle.read_json": "parses a file that open_bundle verified against the manifest, so it holds what capture wrote",
    "capture.bundle_unchanged": "answers False on any error, and the bundle is then written again",
    "capture._old_sums": "answers {} on any error, and every file of the bundle is then written again",
    "text.parse_stored_time": "takes one value of state.json, not a text; anything that is not such a time gives None",
    "context.Host.read_text": "returns the text of a file; parses nothing",
    "disk.read_adopted": "the marker it reads is parsed by target.parse_marker, which has a row",
    "install._read": "returns the bytes of a file; parses nothing",
    "parsers._json": "the JSON step of the rows of parsers",
    "restore_etc.Reference.load_or_take": "reads the reference it took itself, through parse_config_diff and read_tar",
    "restore_etc.Reference._take": "writes an empty archive when there is nothing to take; what it reads goes through read_tar",
    "wayback.finished_restore": "catches every error of state.json and gives no date; the line is said all the same",
    "restore_abandon._read": "catches every error of state.json and gives None; the command goes on and says it cannot read it",
    "snapshots.images": "catches every error of image.json and gives no image",
    "target.read_passphrase": "reads what the person types; parses nothing",
}


def regression_cases(name):
    """The inputs that once crashed the reader `name`, kept as cases (ADR-0020): `tests/fixtures/fuzz-cases/<name>/`."""
    import os
    directory = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "fuzz-cases", name)
    if not os.path.isdir(directory):
        return []
    found = []
    for case in sorted(os.listdir(directory)):
        with open(os.path.join(directory, case), "rb") as fh:
            found.append(fh.read().decode("utf-8", "surrogateescape"))
    return found


def module_failures(module, cases=300, seed=0):
    """{name: failures} of the rows of one module, for its test file."""
    found = {}
    for name, (mod, parse, seeds, allowed) in targets().items():
        if mod == module:
            found[name] = replay(parse, regression_cases(name), allowed) + failures(parse, seeds, cases, seed, allowed)
    return found


def replay(parse, texts, allowed):
    """The kept cases that crash the reader again."""
    found = []
    for text in texts:
        try:
            parse(text)
        except allowed:
            pass
        except Exception as exc:
            found.append((text, exc))
    return found


class ModuleRows:
    """Mixed into the `FuzzTests` of a module's test file with `module` set: broken versions of real input give a
    result or an error for the person, never a crash (E.15). `test_architecture` checks that every module with rows
    has one."""
    module = ""

    def test_broken_input_never_crashes_a_reader(self):
        found = module_failures(self.module)
        self.assertTrue(found)
        for name, crashes in found.items():
            self.assertEqual([(t[:120], repr(e)) for t, e in crashes[:3]], [], name)

