"""The black box of `restore system` (ADR-0117, ADR-0126): a copy of the history of the run on a volume that is not the
system's, so that it outlives a reinstall. The volume is found by its label, or is a folder the person names; it is
never partitioned or formatted here, and nothing in this module may stop the restore: a failure is said once and the
copying ends.
"""
from __future__ import annotations

import os
import stat as statmod
import zlib
from typing import Any, Dict, List, Optional, Tuple

from . import NAME
from .activity import activity
from .context import Context
from .errors import ProgramError
from .files import atomic_write
from .parsers import parse_lsblk, parse_passwd
from .text import warn

LABEL = "atom-box"  # short for ext4 (16), XFS (12), FAT (11): ADR-0128
FOLDER = f"{NAME}-blackbox"  # the folder of the runs, inside the volume or the path
BIG = 1 << 20  # a smaller file is written each time: its cost is nothing, a change inside 2 s would be missed
MOUNT_AT = f"/run/{FOLDER}"  # where a volume that nothing mounted is mounted by this program
OFF, ON = "off", "on"


OWNED_BY_MOUNT = ("vfat", "exfat", "ntfs", "ntfs3")  # no owners of their own: the mount says whose the files are


def labelled(ctx: Context) -> List[Tuple[str, List[str]]]:
    """[(device path, its mount points)] of every filesystem with the label."""
    return [(_path(e), e["mountpoints"]) for e in _volumes(ctx)]


def _path(entry: Dict[str, Any]) -> str:
    return entry["path"] or "/dev/" + entry["name"]


def _volumes(ctx: Context) -> List[Dict[str, Any]]:
    """The entries of `lsblk` of every filesystem with the label (a failed read is no answer: it raises, and the
    caller says so)."""
    res = ctx.runner.run(["lsblk", "-J", "-o", "NAME,PATH,TYPE,LABEL,FSTYPE,MOUNTPOINTS"], check=False)
    if res.returncode != 0:
        raise ProgramError("lsblk failed (exit %d)" % res.returncode)
    found = [e for e in parse_lsblk(res.stdout) if (e["label"] or "").casefold() == LABEL and e["fstype"]]
    # `mkfs.fat` on a whole disk that is not removable adds a table whose one partition starts at sector 0, so
    # the one filesystem is listed on the disk and on its partition
    names = {e["name"] for e in found}
    return [e for e in found if e["parent"] not in names]


class BlackBox:
    """The place the history is copied to: the folder `FOLDER` of the root, then one folder for each run."""

    def __init__(self, ctx: Context, root: str, mounted_here: bool) -> None:
        self.ctx, self.root, self.mounted_here = ctx, root, mounted_here
        self.failed = False

    def copy(self, directory: str, run: str) -> None:
        """Copy the files of the run's directory (not the copy of the tool) into the folder of this run, then flush.
        A big file the box has already is left alone: the difference files are hundreds of MB, and a stick takes tens
        of seconds for them, after every step."""
        if self.failed:
            return
        source = self.ctx.host.path(directory)
        target = os.path.join(self.ctx.host.path(self.root), FOLDER, run)
        try:
            os.makedirs(target, mode=0o700, exist_ok=True)
            with activity("copying the history of this run to the black box"):
                for name in sorted(os.listdir(source)):
                    path = os.path.join(source, name)
                    stat = os.lstat(path)
                    big = stat.st_size >= BIG  # the difference files: text that a stick takes much sooner packed
                    copy = os.path.join(target, name + (".gz" if big else ""))
                    if name == NAME or not statmod.S_ISREG(stat.st_mode) or (big and _same(stat, copy)):
                        continue
                    with open(path, "rb") as fh:
                        data = fh.read()
                    atomic_write(copy, _gzip(data) if big else data, 0o600)
                    os.utime(copy, ns=(stat.st_atime_ns, stat.st_mtime_ns))
            self.ctx.runner.run(["sync"], check=False, mutating=True)
        except (OSError, ProgramError) as exc:
            self.failed = True
            warn("the black box at %s stops here (%s); the restore goes on" % (self.root, exc))

    def close(self) -> None:
        """Unmount what this program mounted."""
        if self.mounted_here and not self.failed:
            self.ctx.runner.run(["umount", self.root], check=False, mutating=True)


def _same(source: os.stat_result, copy: str) -> bool:
    """rsync's quick check on the time of change, which the copy was given: two seconds apart at most, as FAT keeps no
    finer time. The size says nothing of a packed copy."""
    try:
        there = os.stat(copy)
    except OSError:
        return False
    return abs(there.st_mtime - source.st_mtime) < 2


def _gzip(data: bytes) -> bytes:
    """A gzip file of `data`, at the fastest level: the stick is what is slow."""
    packer = zlib.compressobj(1, zlib.DEFLATED, 31)
    return packer.compress(data) + packer.flush()


def open_box(ctx: Context, setting: str, pool: str) -> Optional[BlackBox]:
    """The black box the setting asks for, or None (off, a dry run, or a problem said once: ADR-0117 item 5)."""
    if setting == OFF or ctx.runner.dry_run:
        return None
    if setting != ON:
        return _folder(ctx, setting, pool)
    try:
        volumes = _volumes(ctx)
    except ProgramError as exc:
        warn("the black box is not used: the volumes could not be listed (%s)" % exc)
        return None
    found = [(_path(e), e["mountpoints"]) for e in volumes]
    if not found:
        warn("the black box is on, but no volume has the label %s; nothing is copied" % LABEL)
        return None
    if len(found) > 1:
        warn("the black box is not used: %d volumes have the label %s (%s); remove one, or give a path with "
             "`config set blackbox.volume PATH`" % (len(found), LABEL, ", ".join(
                 "%s%s" % (device, " at " + points[0] if points else "") for device, points in found)))
        return None
    device, points = found[0]
    if points:
        return BlackBox(ctx, points[0], False)
    try:
        ctx.runner.run(["mkdir", "-p", MOUNT_AT], mutating=True)
        ctx.runner.run(["mount"] + _owner(ctx, volumes[0]["fstype"]) + [device, MOUNT_AT], mutating=True)
    except ProgramError as exc:
        warn("the black box is not used: %s could not be mounted (%s)" % (device, exc))
        return None
    return BlackBox(ctx, MOUNT_AT, True)


def _owner(ctx: Context, fstype: str) -> List[str]:
    """The mount options that give the files to the person, as udisks mounts a stick for the one who plugged it in:
    without them only root can add a note beside the history (ADR-0154)."""
    if fstype not in OWNED_BY_MOUNT or ctx.cfg is None:
        return []
    entry = parse_passwd(ctx.host.read_text("/etc/passwd") or "").get(ctx.cfg.user)
    return ["-o", "uid=%d,gid=%d" % (entry.uid, entry.gid)] if entry else []


def _folder(ctx: Context, path: str, pool: str) -> Optional[BlackBox]:
    real = ctx.host.path(path)
    if not os.path.isdir(real) or not os.access(real, os.W_OK):
        warn("the black box is not used: %s is not a folder that can be written" % path)
        return None
    try:
        if os.stat(real).st_dev == os.stat(ctx.host.path(pool)).st_dev:
            warn("the black box at %s is on the file system of the pool, so a reinstall takes it away too" % path)
    except OSError:
        pass
    return BlackBox(ctx, path, False)


def state_line(ctx: Context, setting: str) -> str:
    """What a restore would find for the setting now, in one line, for `status` and `config set` (ADR-0145). It opens,
    mounts and writes nothing."""
    if setting == OFF:
        return "black box: off"
    if setting != ON:
        there = os.path.isdir(ctx.host.path(setting))
        return "black box: the folder %s%s" % (setting, "" if there else ", which is not there now")
    try:
        found = labelled(ctx)
    except ProgramError as exc:
        return "black box: on; the volumes could not be listed (%s)" % exc
    if not found:
        return "black box: on, but no volume has the label %s" % LABEL
    named = ", ".join("%s%s" % (device, " at " + points[0] if points else "") for device, points in found)
    if len(found) > 1:
        return "black box: on, but %d volumes have the label %s (%s), so a restore uses neither" % (len(found), LABEL, named)
    return "black box: %s" % named


def told(setting: str) -> List[str]:
    """What `config set` says when the black box is switched on (ADR-0117 item 2)."""
    if setting == OFF:
        return []
    return ["The black box copies the history of the commands (with the errors and the file names they were given) and "
            "of each restore (the steps done, the text of the run, the names of the files of this system) to %s. That "
            "volume is not encrypted."
            % ("the volume labelled %s" % LABEL if setting == ON else setting)]
