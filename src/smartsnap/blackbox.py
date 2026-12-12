"""The black box of `restore system` (ADR-0117, ADR-0126): a copy of the history of the run on a volume that is not the
system's, so that it outlives a reinstall. The volume is found by its label, or is a folder the person names; it is
never partitioned or formatted here, and nothing in this module may stop the restore: a failure is said once and the
copying ends.
"""
from __future__ import annotations

import os
import stat as statmod
from typing import List, Optional, Tuple

from . import NAME
from .context import Context
from .errors import ProgramError
from .files import atomic_write
from .parsers import parse_lsblk
from .text import warn

LABEL = "atom-box"  # short for ext4 (16), XFS (12), FAT (11): ADR-0128
FOLDER = f"{NAME}-blackbox"  # the folder of the runs, inside the volume or the path
MOUNT_AT = f"/run/{FOLDER}"  # where a volume that nothing mounted is mounted by this program
OFF, ON = "off", "on"


def labelled(ctx: Context) -> List[Tuple[str, List[str]]]:
    """[(device path, its mount points)] of every filesystem with the label, from `lsblk` (a failed read is no answer:
    it raises, and the caller says so)."""
    res = ctx.runner.run(["lsblk", "-J", "-o", "NAME,PATH,TYPE,LABEL,FSTYPE,MOUNTPOINTS"], check=False)
    if res.returncode != 0:
        raise ProgramError("lsblk failed (exit %d)" % res.returncode)
    return [(e["path"] or "/dev/" + e["name"], e["mountpoints"]) for e in parse_lsblk(res.stdout)
            if (e["label"] or "").casefold() == LABEL and e["fstype"]]


class BlackBox:
    """The place the history is copied to: the folder `FOLDER` of the root, then one folder for each run."""

    def __init__(self, ctx: Context, root: str, mounted_here: bool) -> None:
        self.ctx, self.root, self.mounted_here = ctx, root, mounted_here
        self.failed = False

    def copy(self, directory: str, run: str) -> None:
        """Copy the files of the run's directory (not the copy of the tool) into the folder of this run, then flush."""
        if self.failed:
            return
        source = self.ctx.host.path(directory)
        target = os.path.join(self.ctx.host.path(self.root), FOLDER, run)
        try:
            os.makedirs(target, mode=0o700, exist_ok=True)
            for name in sorted(os.listdir(source)):
                path = os.path.join(source, name)
                if name == NAME or not statmod.S_ISREG(os.lstat(path).st_mode):
                    continue
                with open(path, "rb") as fh:
                    atomic_write(os.path.join(target, name), fh.read(), 0o600)
            self.ctx.runner.run(["sync"], check=False, mutating=True)
        except (OSError, ProgramError) as exc:
            self.failed = True
            warn("the black box at %s stops here (%s); the restore goes on" % (self.root, exc))

    def close(self) -> None:
        """Unmount what this program mounted."""
        if self.mounted_here and not self.failed:
            self.ctx.runner.run(["umount", self.root], check=False, mutating=True)


def open_box(ctx: Context, setting: str, pool: str) -> Optional[BlackBox]:
    """The black box the setting asks for, or None (off, a dry run, or a problem said once: ADR-0117 item 5)."""
    if setting == OFF or ctx.runner.dry_run:
        return None
    if setting != ON:
        return _folder(ctx, setting, pool)
    try:
        found = labelled(ctx)
    except ProgramError as exc:
        warn("the black box is not used: the volumes could not be listed (%s)" % exc)
        return None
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
        ctx.runner.run(["mount", device, MOUNT_AT], mutating=True)
    except ProgramError as exc:
        warn("the black box is not used: %s could not be mounted (%s)" % (device, exc))
        return None
    return BlackBox(ctx, MOUNT_AT, True)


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


def told(setting: str) -> List[str]:
    """What `config set` says when the black box is switched on (ADR-0117 item 2)."""
    if setting == OFF:
        return []
    return ["The black box copies the history of each restore (the steps done, the text of the run, the names of the "
            "files of this system) to %s. That volume is not encrypted."
            % ("the volume labelled %s" % LABEL if setting == ON else setting)]
