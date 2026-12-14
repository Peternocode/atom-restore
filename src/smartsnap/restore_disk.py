"""The backup disk of `restore system`: opened by the tool with `--device`, or by hand with `--backup-root`, and the
LUKS UUID that names it across a reboot (spec 7.1, E.21).

The restore only reads the disk, so the tool opens it read-only, and also in a dry run: opening changes neither
the system nor the disk.
"""
from __future__ import annotations

import argparse
import contextlib
import logging
import os
from typing import Iterator, Optional

from . import NAME
from .blockdev import holder_of, lsblk
from .context import Context
from .errors import PreconditionError, WrongPassphrase
from .target import LABEL, MOUNT_OPTIONS, luks_opened, mounted, read_passphrase
from .text import warn

log = logging.getLogger(NAME)

MAPPING = f"{NAME}-restore"
MOUNT = f"/run/{NAME}/restore"
TRIES = 3  # of a typed passphrase (ADR-0119), as cryptsetup asks by itself


@contextlib.contextmanager
def opened(ctx: Context, device: str, passphrase_file: Optional[str]) -> Iterator[str]:
    """The mount point of the backup disk on `device` while the block runs. A disk that is open and mounted already
    (the file manager did it) is used as it is; one that is open, not mounted, is mounted; otherwise it is opened
    with the passphrase. What this opened or mounted is closed again at the end, also on an error."""
    real = os.path.realpath(device)
    tree = lsblk(ctx, real)
    top = tree[0]
    if top.fstype != "crypto_LUKS" or top.label != LABEL:
        raise PreconditionError(f"%s is not a {NAME} backup disk (a LUKS container labelled %s)" % (real, LABEL))
    crypt = next((e for e in tree if e.type == "crypt"), None)
    if crypt is not None and crypt.mountpoints:
        yield crypt.mountpoints[0]
        return
    with contextlib.ExitStack() as stack:
        if crypt is None:
            mapper = _unlocked(ctx, stack, real, passphrase_file)
        else:
            mapper = crypt.path
        yield stack.enter_context(mounted(ctx, mapper, MOUNT, "ro," + MOUNT_OPTIONS, mutating=False))


def _unlocked(ctx: Context, stack: contextlib.ExitStack, device: str, passphrase_file: Optional[str]) -> str:
    """The mapper of `device`, opened read-only. A wrong passphrase that was typed is asked for again; one read from
    a file would only be wrong again."""
    for tried in range(1, TRIES + 1):
        passphrase = read_passphrase(argparse.Namespace(passphrase_file=passphrase_file), new=False)
        try:
            return stack.enter_context(luks_opened(ctx, device, MAPPING, passphrase=passphrase, readonly=True,
                                                   mutating=False))
        except WrongPassphrase:
            if passphrase_file or tried == TRIES:
                raise
            warn("that passphrase does not open the disk; try again (%d of %d)" % (tried + 1, TRIES))
    raise AssertionError("not reached")


def luks_uuid(ctx: Context, backup_root: str) -> Optional[str]:
    """The LUKS UUID of the disk mounted at `backup_root`, or None when it is not on a LUKS container (a copy of the
    backup on a plain disk): `blockdev.holder_of`."""
    holder = holder_of(ctx, backup_root)
    if holder is None or holder.luks is None or not holder.luks.uuid:
        return None
    return holder.luks.uuid.lower()
