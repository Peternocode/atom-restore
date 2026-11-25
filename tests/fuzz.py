"""A small fuzzer of the parsers (spec E.15, M7): it starts from recorded output and breaks it the ways a new version of
a tool, a damaged file or a partial read would, then holds the parser to its contract: a result, or a `ParseError`
with a message for the person, never another exception (which `main` would show as a traceback, E.10).

Standard library only and deterministic for a given seed, so `test_parsers` runs a few hundred cases on every run,
and `tools/measure.py fuzz` many more with a new seed each time.
"""
import json
import random

import helpers  # noqa: F401  (puts src/ on the path)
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


# Seeds that are not recorded output: a configuration and a marker as smartsnap writes them (E.3, E.14).
CONFIG = """pool = "/var/mnt/btr_pool"
snapshot_dir = "_btrbk_snap"
subvolumes = ["home", "var"]
user = "pedro"

[mirror]
target_keep = "1d"
send_every = "daily"

[check]
max_backup_age_days = 7
min_free_local_gib = 30

[[target]]
luks_uuid = "52f41072-4363-4d8e-a64a-02baeebc0c94"
btrfs_uuid = "fb6940c7-716a-4e33-8975-a1384c9c7ae1"
name = "usb-red"

[[exclude]]
path = "/var/home/pedro/.cache"
nocow = false
"""
MARKER = json.dumps({"format": 1, "tool": "smartsnap", "target_id": "52f41072-4363-4d8e-a64a-02baeebc0c94",
                     "luks_uuid": "52f41072-4363-4d8e-a64a-02baeebc0c94",
                     "btrfs_uuid": "fb6940c7-716a-4e33-8975-a1384c9c7ae1", "name": "usb-red", "hostname": "h",
                     "created": "2026-11-16T00:00:00Z"}, indent=2, sort_keys=True)


def targets():
    """{name: (module, parse, seed texts, allowed errors)}; the test file of `module` runs its rows (E.15)."""
    from smartsnap import config_edit, errors, parsers, restore_after, snapshots, target
    fx = _fixture
    rows = {
        "parse_config_diff": ("parsers", parsers.parse_config_diff, [fx("ostree-config-diff.txt"), fx("fresh-config-diff.txt"),
                                                                     fx("kinoite-config-diff.txt")]),
        "parse_rpm_ostree_status": ("parsers", parsers.parse_rpm_ostree_status,
                                    [fx("rpm-ostree-status.json"), fx("fresh-rpm-ostree-status.json"),
                                     fx("kinoite-rpm-ostree-status.json")]),
        "parse_passwd": ("parsers", parsers.parse_passwd, [fx("etc-passwd"), fx("usr-lib-passwd")]),
        "parse_group": ("parsers", parsers.parse_group, [fx("etc-group"), fx("usr-lib-group")]),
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
        "parse_toml": ("config_edit", lambda t: config_edit.parse_toml(t, "config.toml"), [CONFIG]),
        "parse_marker": ("target", lambda t: target.parse_marker(t, "the disk"), [MARKER]),
        "parse_flatpak_list": ("restore_after", restore_after.parse_flatpak_list,
                               [fx("flatpak-system.txt"), fx("flatpak-user.txt")]),
        "parse_date": ("snapshots", snapshots.parse_date, ["2026-11-14", "2026-11-14 15:30", "20261114T1530"]),
    }
    allowed = {"parsers": (ParseError,)}
    return {name: (module, parse, seeds, allowed.get(module, (errors.SmartsnapError,)))
            for name, (module, parse, seeds) in rows.items()}


def module_failures(module, cases=300, seed=0):
    """{name: failures} of the rows of one module, for its test file."""
    return {name: failures(parse, seeds, cases, seed, allowed)
            for name, (mod, parse, seeds, allowed) in targets().items() if mod == module}
