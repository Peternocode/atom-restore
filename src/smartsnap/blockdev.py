"""Block devices, as `lsblk` reports them: what is on a disk, which disks the running system stands on, and which
LUKS disks are connected. What `disk enroll` must know before it formats anything, and what `send` will ask to find
an enrolled disk by its UUID (spec 5.5, E.14). Reads only; nothing here changes a device.
"""
from __future__ import annotations

from typing import Dict, List, NamedTuple, Optional, Set

from .context import Context
from .errors import Failure
from .parsers import parse_lsblk
from .runner import tail

LSBLK_COLUMNS = "NAME,PATH,SIZE,MODEL,FSTYPE,LABEL,UUID,MOUNTPOINTS,TYPE,TRAN"


class Entry(NamedTuple):
    path: str
    name: str
    type: str
    size: int
    model: Optional[str]
    fstype: Optional[str]
    label: Optional[str]
    uuid: Optional[str]
    mountpoints: List[str]
    parent: Optional[str]


def lsblk(ctx: Context, device: str, inverse: bool = False) -> List[Entry]:
    """The device and what is below it (or, `inverse`, what it is made of: the disks and partitions under it)."""
    cmd = ["lsblk", "-J", "-b", "-o", LSBLK_COLUMNS] + (["-s"] if inverse else []) + ["--", device]
    res = ctx.runner.run(cmd, check=False)
    if res.returncode != 0:
        raise Failure("%s is not a block device that lsblk can read: %s" % (device, tail(res.stderr, 1)))
    out = []
    for e in parse_lsblk(res.stdout):
        size = e["size"]
        out.append(Entry(e["path"] or "/dev/" + e["name"], e["name"], e["type"] or "?",
                         int(size) if isinstance(size, (int, str)) and str(size).isdigit() else 0, e["model"],
                         e["fstype"], e["label"], e["uuid"], list(e["mountpoints"]), e["parent"]))
    return out


def model_of(inverse_tree: List[Entry]) -> str:
    """The model of the disk: a partition has none, its disk (an ancestor in the inverse tree) does."""
    for e in inverse_tree:
        if e.model and e.model.strip():
            return e.model.strip()
    return ""


def open_mappings(ctx: Context, device: str) -> List[Entry]:
    """The LUKS mappings open on `device` (`cryptsetup open`, whatever their name), with their mount points."""
    return [e for e in lsblk(ctx, device) if e.type == "crypt"]


def system_paths(ctx: Context) -> Set[str]:
    """Device paths the running system stands on: whatever the pool, `/`, `/boot` and `/var` are made of."""
    found: Set[str] = set()
    for mountpoint in (ctx.cfg.pool, "/", "/boot", "/var"):
        res = ctx.runner.run(["findmnt", "-n", "-o", "SOURCE", "-M", mountpoint], check=False)
        source = res.stdout.strip().split("[")[0]
        if res.returncode == 0 and source.startswith("/dev/"):
            try:
                found.update(e.path for e in lsblk(ctx, source, inverse=True))
            except Failure:
                found.add(source)
    return found


class Holder(NamedTuple):
    source: str            # the device of the mount, without the `[subvolume]` of a btrfs mount
    luks: Optional[Entry]  # the `crypto_LUKS` device it is made of, None on a plain disk


def holder_of(ctx: Context, path: str) -> Optional[Holder]:
    """The device of the file system that holds `path` (a mount point or any directory below one) and the LUKS
    container it is made of; None when the source is not a device. The one answer for the disk of a backup root
    (`restore system`, its C4)."""
    res = ctx.runner.run(["findmnt", "-n", "-o", "SOURCE", "--target", path], check=False)
    source = res.stdout.strip().split("[")[0]
    if res.returncode != 0 or not source.startswith("/dev/"):
        return None
    try:
        tree = lsblk(ctx, source, inverse=True)
    except Failure:
        return Holder(source, None)
    return Holder(source, next((e for e in tree if e.fstype == "crypto_LUKS"), None))


def luks_devices(ctx: Context) -> Dict[str, str]:
    """{LUKS UUID (lower case): device path} of every connected block device that holds a LUKS container."""
    res = ctx.runner.run(["lsblk", "-J", "-o", "NAME,PATH,UUID,FSTYPE"], check=False)
    found: Dict[str, str] = {}
    if res.returncode == 0:
        for e in parse_lsblk(res.stdout):
            if e["fstype"] == "crypto_LUKS" and e["uuid"]:
                found[e["uuid"].lower()] = e["path"] or "/dev/" + e["name"]
    return found
