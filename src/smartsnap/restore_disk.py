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

from .blockdev import lsblk
from .context import Context
from .errors import Failure, PreconditionError
from .runner import tail
from .target import LABEL, MOUNT_OPTIONS, read_passphrase

log = logging.getLogger("smartsnap")

MAPPING = "smartsnap-restore"
MOUNT = "/run/smartsnap/restore"


@contextlib.contextmanager
def opened(ctx: Context, device: str, passphrase_file: Optional[str]) -> Iterator[str]:
    """The mount point of the backup disk on `device` while the block runs. A disk that is open and mounted already
    (the file manager did it) is used as it is; one that is open, not mounted, is mounted; otherwise it is opened
    with the passphrase. What this opened or mounted is closed again at the end, also on an error."""
    real = os.path.realpath(device)
    tree = lsblk(ctx, real)
    top = tree[0]
    if top.fstype != "crypto_LUKS" or top.label != LABEL:
        raise PreconditionError("%s is not a smartsnap backup disk (a LUKS container labelled %s)" % (real, LABEL))
    crypt = next((e for e in tree if e.type == "crypt"), None)
    if crypt is not None and crypt.mountpoints:
        yield crypt.mountpoints[0]
        return
    r = ctx.runner
    opened_here = mounted = False
    try:
        if crypt is None:
            passphrase = read_passphrase(argparse.Namespace(passphrase_file=passphrase_file), new=False)
            res = r.run(["cryptsetup", "open", "--readonly", "--key-file=-", real, MAPPING], check=False, input=passphrase)
            if res.returncode != 0:
                raise Failure("%s could not be opened with that passphrase: %s" % (real, tail(res.stderr, 1)))
            opened_here = True
            mapper = "/dev/mapper/" + MAPPING
        else:
            mapper = crypt.path
        os.makedirs(ctx.host.path(MOUNT), exist_ok=True)
        r.run(["mount", "-o", "ro," + MOUNT_OPTIONS, mapper, MOUNT])
        mounted = True
        yield MOUNT
    finally:
        for do, cmd in ((mounted, ["umount", MOUNT]), (opened_here, ["cryptsetup", "close", MAPPING])):
            if do:
                res = r.run(cmd, check=False)
                if res.returncode != 0:
                    log.warning("`%s` failed: %s", " ".join(cmd), tail(res.stderr, 1))


def luks_uuid(ctx: Context, backup_root: str) -> Optional[str]:
    """The LUKS UUID of the disk mounted at `backup_root`, or None when it is not on a LUKS container (a copy of the
    backup on a plain disk): the source of the mount, then the `crypto_LUKS` device it is made of."""
    res = ctx.runner.run(["findmnt", "-n", "-o", "SOURCE", "--target", backup_root], check=False)
    source = res.stdout.strip().split("[")[0]
    if res.returncode != 0 or not source.startswith("/dev/"):
        return None
    try:
        tree = lsblk(ctx, source, inverse=True)
    except Failure:
        return None
    return next(((e.uuid or "").lower() for e in tree if e.fstype == "crypto_LUKS" and e.uuid), None)
