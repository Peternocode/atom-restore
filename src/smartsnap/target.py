"""The backup target: what an enrolled disk looks like, how to tell that a disk is the one that was enrolled, and its
passphrase (spec 4.2, 5.5, D6, E.14, E.16). `disk enroll` writes this layout, `send` verifies it before it writes
anything, `disk adopt` and `restore system --device` open the disk with the passphrase.
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import stat as statmod
import sys
from typing import Any, Dict, List, Optional

from .config import Target
from .context import Context
from .errors import Failure, PreconditionError
from .render import CONFIG_DIR, TARGET_DIR_PREFIX

LABEL = "smartsnap-backup"  # of the LUKS container and of the btrfs inside it
MARKER = ".smartsnap-target"
KEYS_DIR = os.path.join(CONFIG_DIR, "keys")
MOUNT_OPTIONS = "compress=zstd:3,noatime"
TOOL_DIR = "smartsnap"  # the tool, btrbk and the configuration, refreshed by every `send`
MARKER_FORMAT = 1
MIN_PASSPHRASE = 8


def key_path(luks_uuid: str) -> str:
    return os.path.join(KEYS_DIR, luks_uuid.lower() + ".key")


def subvolume_dir(subvolume: str) -> str:
    return TARGET_DIR_PREFIX + subvolume


def directories(subvolumes: List[str]) -> List[str]:
    """The directories of the layout, in the order they are made."""
    return [TOOL_DIR] + [subvolume_dir(sv) for sv in subvolumes]


def marker_text(ctx: Context, luks_uuid: str, btrfs_uuid: str, name: str) -> str:
    return json.dumps({"format": MARKER_FORMAT, "tool": "smartsnap", "target_id": luks_uuid.lower(),
                       "luks_uuid": luks_uuid.lower(), "btrfs_uuid": btrfs_uuid.lower(), "name": name,
                       "hostname": ctx.hostname, "created": ctx.now().strftime("%Y-%m-%dT%H:%M:%SZ")},
                      indent=2, sort_keys=True) + "\n"


def check_marker(text: Optional[str], target: Target, filesystem_uuid: str) -> None:
    """Raise Failure unless `text` (the marker file of the mounted disk) and the UUID of the mounted file system
    both say that this is the disk that was enrolled as `target`."""
    who = "%s (LUKS %s)" % (target.name, target.luks_uuid)
    if text is None:
        raise Failure("the disk opened for %s has no %s: it is not a smartsnap backup disk" % (who, MARKER))
    try:
        marker: Any = json.loads(text)
    except ValueError:
        marker = None
    if not isinstance(marker, dict) or marker.get("tool") != "smartsnap" or marker.get("format") != MARKER_FORMAT:
        raise Failure("%s of the disk opened for %s is not a smartsnap marker" % (MARKER, who))
    found: Dict[str, str] = {k: str(marker.get(k, "")).lower() for k in ("target_id", "btrfs_uuid")}
    if found["target_id"] != target.luks_uuid.lower():
        raise Failure("the marker of the disk opened for %s names another disk (%s)" % (who, found["target_id"] or "none"))
    if found["btrfs_uuid"] != target.btrfs_uuid.lower() or filesystem_uuid.lower() != target.btrfs_uuid.lower():
        raise Failure("the file system of the disk opened for %s is not the one enrolled (enrolled %s, marker %s, "
                      "mounted %s)" % (who, target.btrfs_uuid.lower(), found["btrfs_uuid"] or "none", filesystem_uuid.lower() or "none"))


def read_passphrase(args: argparse.Namespace, new: bool = True) -> str:
    """From --passphrase-file, or typed on a terminal: a new one twice, with at least MIN_PASSPHRASE characters;
    the one of an existing disk (`disk adopt`) once."""
    if args.passphrase_file:
        try:
            st = os.stat(args.passphrase_file)
            with open(args.passphrase_file, "r", encoding="utf-8") as fh:
                text = fh.read()
        except OSError as exc:
            raise Failure("cannot read %s: %s" % (args.passphrase_file, exc))
        if statmod.S_IMODE(st.st_mode) & 0o077:
            raise Failure("%s is readable by others; make it private (chmod 600) first" % args.passphrase_file)
        passphrase = text[:-1] if text.endswith("\n") else text
    else:
        if not sys.stdin or not sys.stdin.isatty():
            raise PreconditionError("the passphrase is asked for on a terminal; there is none (use --passphrase-file)")
        if not new:
            return getpass.getpass("Passphrase of the backup disk: ")
        passphrase = getpass.getpass("New passphrase for the backup disk: ")
        if getpass.getpass("Again: ") != passphrase:
            raise Failure("the two passphrases differ; nothing was changed")
    if new and len(passphrase) < MIN_PASSPHRASE:
        raise Failure("the passphrase must have at least %d characters; nothing was changed" % MIN_PASSPHRASE)
    return passphrase
