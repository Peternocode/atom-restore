"""Snapshots, wherever they are kept: finding them, listing them, choosing one (spec 6, E.17).

`smartsnap list` is here, and `restore_path` uses the rest. Both run on any Linux with Python 3.9 (D8), so this
module imports only what runs there, and reads the configuration only when it needs the pool of the local
snapshots: with `--backup-root` it never does.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
from typing import Any, Dict, List, NamedTuple, Optional, Tuple

from .config import load_config
from .context import Context
from .errors import EXIT_OK, Failure, PreconditionError
from .parsers import parse_snapshot_name

LOCAL = "local"
TARGET = "target"
BUNDLE_IMAGE = ".smartsnap/capture/image.json"  # in a `home` snapshot: the capture bundle of that moment (5.4)
# Where the subvolumes of the Fedora Atomic layout are mounted (3.1). `/home` is a symlink to `/var/home`.
SUBVOLUME_MOUNTS = (("home", "/var/home"), ("var", "/var"))


class Snapshot(NamedTuple):
    subvolume: str
    taken: datetime.datetime  # as written in the name: btrbk's local time, minute resolution
    counter: int              # btrbk's _N for a second snapshot in the same minute
    name: str
    location: str             # LOCAL or TARGET
    path: str                 # the directory of the snapshot, as the program knows it (see Host)

    @property
    def key(self) -> Tuple[datetime.datetime, int, bool]:
        """Newest last; at the same moment the local copy is preferred (it is on the faster disk)."""
        return (self.taken, self.counter, self.location == LOCAL)


def _scan(ctx: Context, directory: str, location: str) -> List[Snapshot]:
    found = []
    for entry in ctx.host.listdir(directory) or []:
        parsed = parse_snapshot_name(entry)
        full = os.path.join(directory, entry)
        if parsed is not None and os.path.isdir(ctx.host.path(full)):
            found.append(Snapshot(parsed.subvolume, parsed.time, parsed.counter, entry, location, full))
    return found


def local_snapshots(ctx: Context) -> List[Snapshot]:
    """The snapshots in the pool of this machine. Needs the configuration (a missing file gives the defaults)."""
    cfg = load_config(ctx.config_path)
    return _scan(ctx, os.path.join(cfg.pool, cfg.snapshot_dir), LOCAL)


def target_snapshots(ctx: Context, root: str) -> List[Snapshot]:
    """The snapshots on a backup disk that is mounted at `root`: `bazzite_<subvolume>/<subvolume>.<time>` (4.2)."""
    if not os.path.isdir(ctx.host.path(root)):
        raise PreconditionError("%s is not a directory; open the backup disk and mount it there first" % root)
    found: List[Snapshot] = []
    for entry in ctx.host.listdir(root) or []:
        if entry.startswith("bazzite_"):
            found += _scan(ctx, os.path.join(root, entry), TARGET)
    return found


def find_snapshots(ctx: Context, backup_root: Optional[str], source: Optional[str]) -> List[Snapshot]:
    """Where to look: a backup disk opened by hand (`--backup-root`) or this machine's pool, never both, so that
    the same command gives the same answer on any Linux. `source` (`local` or `target`) says which, when the
    default is not wanted."""
    if source == TARGET and not backup_root:
        raise PreconditionError("--from target needs --backup-root: the disk, opened and mounted by hand")
    if backup_root and source != LOCAL:
        return sorted(target_snapshots(ctx, backup_root), key=lambda s: s.key)
    return sorted(local_snapshots(ctx), key=lambda s: s.key)


def image_versions(ctx: Context, snapshots: List[Snapshot]) -> Dict[datetime.datetime, str]:
    """{moment: image version} from the capture bundles inside the `home` snapshots. A bundle is root-only and
    lives in `home`, so the `var` snapshot of the same moment takes the version of its `home` partner."""
    found: Dict[datetime.datetime, str] = {}
    for snap in snapshots:
        if snap.subvolume != "home":
            continue
        text = ctx.host.read_text(os.path.join(snap.path, BUNDLE_IMAGE), soft=True)
        try:
            version = json.loads(text)["version"] if text else None
        except (ValueError, KeyError, TypeError):
            version = None
        if isinstance(version, str):
            found[snap.taken] = version
    return found


def parse_date(text: str) -> datetime.datetime:
    """`--date`: `2026-11-14` (the end of that day), `2026-11-14 15:30`, `2026-11-14T15:30` or btrbk's own
    `20261114T1530`. The time is local, like the names of the snapshots."""
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y%m%dT%H%M"):
        try:
            return datetime.datetime.strptime(text, fmt)
        except ValueError:
            pass
    try:
        day = datetime.datetime.strptime(text, "%Y-%m-%d")
    except ValueError:
        raise Failure("not a date: %r (use 2026-11-14, \"2026-11-14 15:30\" or 20261114T1530)" % text)
    return day.replace(hour=23, minute=59, second=59)


def choose_snapshot(snapshots: List[Snapshot], subvolume: str, not_after: Optional[datetime.datetime]) -> Snapshot:
    """The newest snapshot of `subvolume` taken at or before `not_after` (default: the newest there is)."""
    mine = [s for s in snapshots if s.subvolume == subvolume]
    if not mine:
        raise Failure("no snapshot of %s found" % subvolume)
    usable = [s for s in mine if not_after is None or s.taken <= not_after]
    if not usable:
        raise Failure("no snapshot of %s at or before %s; the oldest is from %s"
                      % (subvolume, not_after.strftime("%Y-%m-%d %H:%M"), min(mine, key=lambda s: s.key).taken.strftime("%Y-%m-%d %H:%M")))
    return max(usable, key=lambda s: s.key)


def resolve_path(path: str) -> Tuple[str, str, str]:
    """(subvolume, path inside it, the normalised absolute path) of `path`, by the layout of 3.1: `/home` is
    `/var/home`, which is the subvolume `home`; everything else under `/var` is `var`."""
    full = os.path.abspath(path)
    if full == "/home" or full.startswith("/home/"):
        full = "/var" + full
    for subvolume, mount in sorted(SUBVOLUME_MOUNTS, key=lambda m: -len(m[1])):
        if full == mount or full.startswith(mount + "/"):
            return subvolume, full[len(mount):].lstrip("/"), full
    raise Failure("%s is not in a backed-up subvolume: only /home (that is /var/home) and /var are" % full)


def _row(snap: Snapshot, versions: Dict[datetime.datetime, str]) -> Dict[str, Any]:
    return {"date": snap.taken.strftime("%Y-%m-%dT%H:%M"), "subvolume": snap.subvolume, "name": snap.name,
            "image_version": versions.get(snap.taken), "location": snap.location, "path": snap.path}


def cmd_list(ctx: Context, args: argparse.Namespace) -> int:
    snapshots = find_snapshots(ctx, args.backup_root, None)
    versions = image_versions(ctx, snapshots)
    rows = [_row(s, versions) for s in snapshots]
    if args.json:
        print(json.dumps(rows, indent=2, sort_keys=True))
    elif not rows:
        print("no snapshots found")
    else:
        print("%-16s  %-9s  %-15s  %s" % ("DATE", "SUBVOLUME", "IMAGE", "LOCATION"))
        for r in rows:
            print("%-16s  %-9s  %-15s  %s" % (r["date"].replace("T", " "), r["subvolume"], r["image_version"] or "-", r["location"]))
    return EXIT_OK
