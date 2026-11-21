"""Parsers of command output and system files: pure functions, unit tested against recorded output.

Portable (spec D8): nothing here may depend on the configuration or on a Bazzite host.
"""
from __future__ import annotations

import datetime
import json
import re
from typing import Any, Dict, Iterator, List, NamedTuple, Optional, Sequence, Tuple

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


def parse_rpm_ostree_status(text: str) -> Dict[str, Any]:
    """Extract the booted deployment from `rpm-ostree status --json` (see spec 5.4)."""
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise ParseError("rpm-ostree status is not valid JSON: %s" % exc)
    booted = [d for d in data.get("deployments", []) if d.get("booted")]
    if not booted:
        raise ParseError("rpm-ostree status lists no booted deployment")
    d = booted[0]
    ref = d.get("container-image-reference")
    if not ref:
        raise ParseError("booted deployment has no container-image-reference (not an image-based system?)")
    return {
        "reference": ref,
        "digest": d.get("container-image-reference-digest"),
        "version": d.get("version"),
        "timestamp": d.get("timestamp"),
        "checksum": d.get("checksum"),
        "pinned": bool(d.get("pinned")),
        "layered_requested": d.get("requested-packages", []),
        "layered_installed": d.get("packages", []),
        "local_packages": d.get("requested-local-packages", []),
        "overrides_replace": d.get("requested-base-local-replacements", []),
        "overrides_remove": d.get("requested-base-removals", []),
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


def parse_passwd(text: str) -> Dict[str, PasswdEntry]:
    return {f[0]: PasswdEntry(f[0], int(f[2]), int(f[3]), f[5], f[6]) for f in _colon_records(text, "passwd", 7)}


def parse_group(text: str) -> Dict[str, int]:
    return {f[0]: int(f[2]) for f in _colon_records(text, "group", 3)}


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
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise ParseError("findmnt output is not valid JSON: %s" % exc)
    out: List[Mount] = []

    def walk(nodes: List[Dict[str, Any]]) -> None:
        for n in nodes:
            out.append(Mount(n.get("target", ""), n.get("source", ""), n.get("fstype", ""),
                             parse_mount_options(n.get("options", ""))))
            walk(n.get("children", []))

    walk(data.get("filesystems", []))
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
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise ParseError("lsblk output is not valid JSON: %s" % exc)
    out: List[Dict[str, Any]] = []

    def walk(nodes: List[Dict[str, Any]], parent: Optional[str]) -> None:
        for n in nodes:
            out.append({
                "name": n.get("name"),
                "path": n.get("path"),
                "type": n.get("type"),
                "tran": n.get("tran"),
                "uuid": n.get("uuid"),
                "fstype": n.get("fstype"),
                "label": n.get("label"),
                "size": n.get("size"),
                "model": n.get("model"),
                "mountpoints": [m for m in (n.get("mountpoints") or []) if m],
                "parent": parent,
            })
            walk(n.get("children", []), n.get("name"))

    walk(data.get("blockdevices", []), None)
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
