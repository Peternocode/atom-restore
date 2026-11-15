"""The backup target: what an enrolled disk looks like, and how to tell that a disk is the one that was enrolled
(spec 4.2, 5.5, D6, E.14, E.16). `disk enroll` writes this layout, `send` verifies it before it writes anything.
"""
from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

from .config import Target
from .context import Context
from .errors import Failure
from .render import CONFIG_DIR, TARGET_DIR_PREFIX

MARKER = ".smartsnap-target"
KEYS_DIR = os.path.join(CONFIG_DIR, "keys")
MOUNT_OPTIONS = "compress=zstd:3,noatime"
TOOL_DIR = "smartsnap"  # the tool, btrbk and the configuration, refreshed by every `send`
MARKER_FORMAT = 1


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
