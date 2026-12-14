"""Parsers of command output and system files: pure functions, unit tested against recorded output.

Portable (spec D8): nothing here may depend on the configuration or on a Bazzite host.
"""
from __future__ import annotations

import datetime
import json
import re
from typing import Any, Dict, Iterator, List, NamedTuple, Optional, Sequence, Tuple

from . import NAME
from .errors import ParseError


class ConfigDiffEntry(NamedTuple):
    flag: str  # M modified, A added, D deleted
    path: str  # relative to /etc


def parse_config_diff(text: str) -> List[ConfigDiffEntry]:
    out = []
    for lineno, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        m = re.match(r"^([MAD])\s+(\S.*)$", line)
        if not m:
            raise ParseError("config-diff line %d not understood: %r" % (lineno, line))
        out.append(ConfigDiffEntry(m.group(1), m.group(2)))
    return out


# The JSON of a tool is checked for the shape the code relies on, so that output of another version is a ParseError
# with the place named, never a TypeError deep in a command (found by fuzzing the parsers, M7, E.15).

def _json(text: str, what: str) -> Any:
    try:
        return json.loads(text)
    except ValueError as exc:
        raise ParseError("%s is not valid JSON: %s" % (what, exc))


def _type_name(value: Any) -> str:
    return {dict: "an object", list: "a list", str: "a string", bool: "true or false", type(None): "null"}.get(
        type(value), "a number")


def _object(value: Any, what: str) -> Dict[str, Any]:
    if not isinstance(value, dict):
        raise ParseError("%s: expected an object, found %s" % (what, _type_name(value)))
    return value


def _objects(value: Any, what: str) -> List[Dict[str, Any]]:
    """A list of objects; a missing or null list is empty."""
    if value is None:
        return []
    if not isinstance(value, list):
        raise ParseError("%s: expected a list, found %s" % (what, _type_name(value)))
    return [_object(v, what) for v in value]


def _text(value: Any, what: str, default: Optional[str] = "") -> Optional[str]:
    """A string; missing or null is `default`."""
    if value is None:
        return default
    if not isinstance(value, str):
        raise ParseError("%s: expected a string, found %s" % (what, _type_name(value)))
    return value


def _texts(value: Any, what: str) -> List[str]:
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ParseError("%s: expected a list of strings" % what)
    return list(value)


def parse_rpm_ostree_deployments(text: str) -> List[Dict[str, Any]]:
    """Every deployment of `rpm-ostree status --json`, as objects, with the fields that the restore reads of them
    checked for their type (phase A, E.21; found by the fuzzer, M10)."""
    data = _object(_json(text, "rpm-ostree status"), "rpm-ostree status")
    deployments = _objects(data.get("deployments"), "rpm-ostree status: deployments")
    for d in deployments:
        _texts(d.get("requested-packages"), "rpm-ostree status: requested-packages")
        for key in ("container-image-reference", "container-image-reference-digest", "id", "osname", "checksum"):
            _text(d.get(key), "rpm-ostree status: " + key, None)
    return deployments


def parse_rpm_ostree_transaction(text: str) -> Optional[str]:
    """The change rpm-ostree is making now, by its name (`rpm-ostree status --json`: `transaction` is null, or a
    list that begins with it), or None."""
    value = _object(_json(text, "rpm-ostree status"), "rpm-ostree status").get("transaction")
    if not value:
        return None
    if not isinstance(value, list):
        raise ParseError("rpm-ostree status: transaction is not a list")
    return _text(value[0], "rpm-ostree status: transaction", None) or "unnamed"


def parse_lock_holders(text: str, path: str) -> List[str]:
    """The commands that hold a lock on `path` in the output of `lslocks -n -o COMMAND,PID,PATH --notruncate`, each
    as `command (pid)`: the lock is the flag that every tool built on libostree takes while it changes the system."""
    found = []
    for line in text.splitlines():
        fields = line.split()
        if len(fields) >= 3 and fields[-1] == path:
            found.append("%s (%s)" % (" ".join(fields[:-2]), fields[-2]))
    return found


def parse_rpm_ostree_status(text: str) -> Dict[str, Any]:
    """Extract the booted deployment from `rpm-ostree status --json` (see spec 5.4)."""
    data = _object(_json(text, "rpm-ostree status"), "rpm-ostree status")
    booted = [d for d in _objects(data.get("deployments"), "rpm-ostree status: deployments") if d.get("booted")]
    if not booted:
        raise ParseError("rpm-ostree status lists no booted deployment")
    d = booted[0]
    what = "rpm-ostree status: the booted deployment"
    ref = _text(d.get("container-image-reference"), what + ": container-image-reference")
    if not ref:
        origin = d.get("origin")
        if isinstance(origin, str) and origin:  # an ostree branch, as Fedora's own ISOs install (M9, Q26)
            raise ParseError("the booted deployment comes from the ostree branch %s, not from a container image; "
                             f"{NAME} needs a system booted from an image (spec 2.3)" % origin)
        raise ParseError("booted deployment has no container-image-reference (not an image-based system?)")
    return {
        "reference": ref,
        "digest": _text(d.get("container-image-reference-digest"), what, None),
        "version": _text(d.get("version"), what + ": version", None),
        "timestamp": d.get("timestamp"),
        "checksum": _text(d.get("checksum"), what + ": checksum", None),
        "pinned": bool(d.get("pinned")),
        "layered_requested": _texts(d.get("requested-packages"), what + ": requested-packages"),
        "layered_installed": _texts(d.get("packages"), what + ": packages"),
        "local_packages": _texts(d.get("requested-local-packages"), what + ": requested-local-packages"),
        "overrides_replace": _texts(d.get("requested-base-local-replacements"), what + ": requested-base-local-replacements"),
        "overrides_remove": _texts(d.get("requested-base-removals"), what + ": requested-base-removals"),
    }


def image_name(reference: str) -> str:
    """'ostree-image-signed:docker://ghcr.io/ublue-os/bazzite-nvidia-open:stable' -> 'ghcr.io/ublue-os/bazzite-nvidia-open'."""
    if "://" in reference:
        ref = reference.split("://", 1)[1]
    else:  # e.g. ostree-unverified-registry:ghcr.io/x/y:tag
        ref = re.sub(r"^ostree-[a-z-]+:", "", reference)
    ref = ref.split("@", 1)[0]
    last = ref.rsplit("/", 1)[-1]
    if ":" in last:
        ref = ref.rsplit(":", 1)[0]
    return ref


class PasswdEntry(NamedTuple):
    name: str
    uid: int
    gid: int
    home: str
    shell: str


def _colon_records(text: str, kind: str, min_fields: int) -> Iterator[List[str]]:
    """The records of an account file (`passwd`, `group`): one per line, fields split by `:`."""
    for line in text.splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        fields = line.split(":")
        if len(fields) < min_fields:
            raise ParseError("%s line not understood: %r" % (kind, line))
        yield fields


def _number(field: str, kind: str, fields: List[str]) -> int:
    if not field.isdigit():
        raise ParseError("%s line has no number where the id belongs: %r" % (kind, ":".join(fields)))
    return int(field)


def parse_passwd(text: str) -> Dict[str, PasswdEntry]:
    return {f[0]: PasswdEntry(f[0], _number(f[2], "passwd", f), _number(f[3], "passwd", f), f[5], f[6])
            for f in _colon_records(text, "passwd", 7)}


def parse_group(text: str) -> Dict[str, int]:
    return {f[0]: _number(f[2], "group", f) for f in _colon_records(text, "group", 3)}


# The kinds of local change that `semanage export` prints (recorded on the base VM image, tests/fixtures)
SEMANAGE_KINDS = ("boolean", "login", "interface", "user", "port", "node", "fcontext", "module", "ibendport", "ibpkey",
                  "permissive")


def parse_semanage_export(text: str) -> List[str]:
    """The local changes of SELinux in the output of `semanage export`, one command per line, without the `-D`
    lines that delete every local change of a kind first (7.6)."""
    out = []
    for line in text.splitlines():
        words = line.split()
        if not words:
            continue
        if words[0] not in SEMANAGE_KINDS or len(words) < 2:
            raise ParseError("semanage export line not understood: %r" % line)
        if words[1:] != ["-D"]:
            out.append(line.strip())
    return out


# The fields of each account file, and those that hold a number (restore_accounts, 7.6)
ACCOUNT_FIELDS = {"passwd": (7, (2, 3)), "group": (4, (2,)), "shadow": (2, ()), "gshadow": (4, ()),
                  "subuid": (3, (1, 2)), "subgid": (3, (1, 2))}


def parse_account_file(text: str, kind: str) -> List[List[str]]:
    """The records of an account file of /etc as lists of fields, in their order; `kind` names the file."""
    count, numbers = ACCOUNT_FIELDS[kind]
    records = list(_colon_records(text, kind, count))
    for f in records:
        for i in numbers:
            _number(f[i], kind, f)
    return records


class FstabEntry(NamedTuple):
    spec: str
    mountpoint: str
    fstype: str
    options: Dict[str, Optional[str]]


def parse_mount_options(opts: str) -> Dict[str, Optional[str]]:
    out: Dict[str, Optional[str]] = {}
    for item in opts.split(","):
        if not item:
            continue
        key, _, value = item.partition("=")
        out[key] = value if "=" in item else None
    return out


def parse_fstab(text: str) -> List[FstabEntry]:
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        f = line.split()
        if len(f) < 4:
            raise ParseError("fstab line not understood: %r" % line)
        out.append(FstabEntry(f[0], f[1], f[2], parse_mount_options(f[3])))
    return out


class Mount(NamedTuple):
    target: str
    source: str
    fstype: str
    options: Dict[str, Optional[str]]


def parse_findmnt(text: str) -> List[Mount]:
    """Parse `findmnt -J` output, flattening nested children."""
    what = "findmnt output"
    data = _object(_json(text, what), what)
    out: List[Mount] = []

    def walk(nodes: List[Dict[str, Any]]) -> None:
        for n in nodes:
            out.append(Mount(_text(n.get("target"), what), _text(n.get("source"), what), _text(n.get("fstype"), what),
                             parse_mount_options(_text(n.get("options"), what) or "")))
            walk(_objects(n.get("children"), what))

    walk(_objects(data.get("filesystems"), what))
    return out


class Subvol(NamedTuple):
    id: int
    gen: int
    top_level: int
    path: str


def parse_subvolume_list(text: str) -> List[Subvol]:
    out = []
    for line in text.splitlines():
        if not line.strip():
            continue
        m = re.match(r"^ID (\d+) gen (\d+) top level (\d+) path (.+)$", line)
        if not m:
            raise ParseError("btrfs subvolume list line not understood: %r" % line)
        path = m.group(4)
        if path.startswith("<FS_TREE>/"):
            path = path[len("<FS_TREE>/"):]
        out.append(Subvol(int(m.group(1)), int(m.group(2)), int(m.group(3)), path))
    return out


def nested_subvolumes(subvols: List[Subvol], parents: Sequence[str]) -> List[Tuple[str, Subvol]]:
    """Subvolumes located inside any of the named top-level subvolumes: [(parent, subvol)]."""
    out = []
    for sv in subvols:
        for p in parents:
            if sv.path.startswith(p + "/"):
                out.append((p, sv))
                break
    return out


class BtrbkSummary(NamedTuple):
    full: int           # subvolumes received without a parent (`***`)
    incremental: int    # subvolumes received incrementally (`>>>`)
    deleted: int        # subvolumes deleted by the retention (`---`)
    errors: List[str]   # lines marked `!!!`


_SUMMARY_LINE = re.compile(r"^(\*\*\*|>>>|---|!!!) (?! )(\S.*)$")


def parse_btrbk_summary(text: str) -> BtrbkSummary:
    """What a `btrbk run` or `resume` did, from its "Backup Summary" (btrbk 0.32.7 source): one line per subvolume,
    marked `***`, `>>>`, `---` or `!!!` and a single space. The legend of the summary uses the same marks followed
    by two spaces, and the rules around it are runs of dashes; neither is counted."""
    counts = {"***": 0, ">>>": 0, "---": 0}
    errors: List[str] = []
    for line in text.splitlines():
        m = _SUMMARY_LINE.match(line)
        if not m:
            continue
        if m.group(1) == "!!!":
            errors.append(m.group(2))
        else:
            counts[m.group(1)] += 1
    return BtrbkSummary(counts["***"], counts[">>>"], counts["---"], errors)


def parse_btrbk_version(text: str) -> Tuple[int, ...]:
    m = re.search(r"version (\d+(?:\.\d+)+)", text)
    if not m:
        raise ParseError("cannot read btrbk version from: %r" % text.strip()[:80])
    return tuple(int(x) for x in m.group(1).split("."))


class SnapshotName(NamedTuple):
    subvolume: str
    time: datetime.datetime  # naive, as written by btrbk (local time)
    counter: int


def parse_btrfs_du(text: str) -> int:
    """The exclusive bytes of `btrfs filesystem du -s --raw <path>`: a header `Total Exclusive Set shared Filename`
    and one line of numbers (recorded on the host, tests/fixtures/btrfs-du-savepoint.txt). The exclusive part is what
    deleting that subvolume frees, without quotas."""
    for line in reversed(text.splitlines()):
        fields = line.split()
        if len(fields) >= 4 and fields[0].isdigit() and fields[1].isdigit():
            return int(fields[1])
    raise ParseError("no sizes in the output of btrfs filesystem du: %r" % text.strip()[:80])


# The directory of a subvolume on the backup disk: bazzite_home, bazzite_var (4.2). A part of the format of the disk
# (E.2), defined here because the portable `snapshots` reads it and `render` writes it (ADR-0003).
TARGET_DIR_PREFIX = "bazzite_"
SAVEPOINT_SUFFIX = "-savepoint"  # the snapshot_name of a savepoint: home-savepoint.<ts> (spec 5.3, 5.9)


def parse_snapshot_name(name: str) -> Optional[SnapshotName]:
    """btrbk `timestamp_format long`: <subvol>.YYYYMMDDTHHMM[_N]."""
    m = re.match(r"^(?P<sub>.+)\.(?P<ts>\d{8}T\d{4})(?:_(?P<n>\d+))?$", name)
    if not m:
        return None
    try:
        ts = datetime.datetime.strptime(m.group("ts"), "%Y%m%dT%H%M")
    except ValueError:
        return None
    return SnapshotName(m.group("sub"), ts, int(m.group("n") or 0))


def parse_lsblk(text: str) -> List[Dict[str, Any]]:
    """Flatten `lsblk -J` into dicts with name, path, type, tran, uuid, fstype, label, size, model, mountpoints, parent
    (a field that lsblk was not asked for is None; the parent comes first, then its children)."""
    what = "lsblk output"
    data = _object(_json(text, what), what)
    out: List[Dict[str, Any]] = []

    def walk(nodes: List[Dict[str, Any]], parent: Optional[str]) -> None:
        for n in nodes:
            fields = {k: _text(n.get(k), "%s: %s" % (what, k), None)
                      for k in ("name", "path", "type", "tran", "uuid", "fstype", "label", "model")}
            size = n.get("size")  # bytes with -b, else lsblk's text; blockdev reads what is not a number as 0
            mountpoints = n.get("mountpoints")
            if mountpoints is not None and not isinstance(mountpoints, list):
                raise ParseError("%s: mountpoints: expected a list, found %s" % (what, _type_name(mountpoints)))
            fields.update(size=size, parent=parent,
                          mountpoints=[m for m in (_text(m, what + ": mountpoints", None) for m in mountpoints or []) if m])
            out.append(fields)
            walk(_objects(n.get("children"), what), fields["name"])

    walk(_objects(data.get("blockdevices"), what), None)
    return out


def parse_bluetoothctl_list(text: str) -> List[str]:
    return sorted({m.group(1).upper() for m in re.finditer(r"^Controller ([0-9A-Fa-f:]{17})\b", text, re.M)})


def parse_subvolume_show(text: str) -> Dict[str, str]:
    """`btrfs subvolume show PATH`: {"Name": …, "UUID": …, "Parent UUID": …, "Received UUID": …, "Subvolume ID": …,
    "Flags": …}; "-" stands for none, as btrfs prints it. The list of snapshots after "Snapshot(s):" is skipped."""
    fields: Dict[str, str] = {}
    for line in text.splitlines()[1:]:
        if line.strip().startswith("Snapshot(s):"):
            break
        key, sep, value = line.strip().partition(":")
        if sep:
            fields[key.strip()] = value.strip()
    if "Subvolume ID" not in fields:
        raise ParseError("not the output of btrfs subvolume show: %r" % text[:80])
    return fields


def parse_lsattr_nocow(text: str) -> bool:
    """`lsattr -d PATH` prints '<flags> <path>'; the C flag means no-CoW."""
    fields = text.split()
    return bool(fields) and "C" in fields[0]


def unescape_mountinfo(field: str) -> str:
    return re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), field)


def parse_lsattr_recursive(text: str) -> List[Tuple[str, str]]:
    """(flags, path) pairs from `lsattr -R`; directory headers and blank lines are skipped."""
    out = []
    for line in text.splitlines():
        m = re.match(r"^([-A-Za-z]{10,}) (.+)$", line)
        if m:
            out.append((m.group(1), m.group(2)))
    return out


def parse_would_relabel(text: str) -> List[str]:
    """The `Would relabel` lines of `restorecon -n -v`. It also says of each file of a customizable type, as those of
    containers, that it keeps the label: that is nothing left to do."""
    return [line for line in text.splitlines() if line.startswith("Would relabel ")]
