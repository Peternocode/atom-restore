"""A capture bundle as a restore reads it (spec 5.4, E.2, E.21): inside a `home` snapshot, verified before use."""
from __future__ import annotations

import hashlib
import json
import os
from typing import Any, Dict, List, Optional

from . import NAME
from .context import Context
from .errors import VerificationError

BUNDLE_IN_HOME = f".{NAME}/capture"  # /var/home/.smartsnap/capture, relative to the `home` subvolume (4.1)
FORMAT = 2  # written by capture; format 1, before M13, is still read (E.2, ADR-0087)
READ_FORMATS = (1, 2)
# The names of the files of a bundle (E.2), one constant each: `capture` writes them and the readers of `restore
# system` read them by these names, so a name cannot change on one side only (F3 of the review of M17).
ETC_TAR = "etc.tar"
ETC_DIFF = "etc-diff.txt"
USR_ETC_SUMS = "usr-etc-sums.json"
IMAGE = "image.json"
KARGS = "kargs.txt"
MACHINE = "machine.json"
SELINUX_LOCAL = "selinux-local.txt"
USR_LIB_PASSWD, USR_LIB_GROUP, ETC_PASSWD, ETC_GROUP = "usr-lib-passwd", "usr-lib-group", "etc-passwd", "etc-group"
FLATPAK_SYSTEM, FLATPAK_USER = "flatpak-system.txt", "flatpak-user.txt"
SUBVOLUMES = "subvolumes.json"
DIFFERENCES = "differences.json"
FSTAB, CRYPTTAB = "fstab", "crypttab"
MANIFEST = "manifest.json"
FILES = (ETC_TAR, ETC_DIFF, USR_ETC_SUMS, IMAGE, KARGS, MACHINE, SELINUX_LOCAL, USR_LIB_PASSWD, USR_LIB_GROUP,
         ETC_PASSWD, ETC_GROUP, FLATPAK_SYSTEM, FLATPAK_USER, SUBVOLUMES, DIFFERENCES, FSTAB, CRYPTTAB, MANIFEST)
# What `restore system` reads; the flatpak lists, fstab and crypttab are optional in a bundle (E.1). Format 2 always
# has the files of M13 but the export of SELinux, which is absent when SELinux is off: a reader that finds one of them
# missing in a bundle of format 2 is reading a damaged bundle, not an older one (F3 of the review of M17).
REQUIRED = (IMAGE, KARGS, MACHINE, ETC_DIFF, ETC_TAR, SUBVOLUMES, USR_LIB_PASSWD, USR_LIB_GROUP, ETC_PASSWD,
            ETC_GROUP)
REQUIRED_BY_FORMAT = {1: REQUIRED, 2: REQUIRED + (DIFFERENCES, USR_ETC_SUMS)}


class Bundle:
    """The verified files of one bundle, read on demand from the snapshot (which is read-only)."""

    def __init__(self, ctx: Context, directory: str, manifest: Dict[str, Any]) -> None:
        self.ctx, self.directory, self.manifest = ctx, directory, manifest

    def path(self, name: str) -> str:
        return os.path.join(self.directory, name)

    def has(self, name: str) -> bool:
        return name in self.manifest["files"]

    def read_bytes(self, name: str) -> bytes:
        with open(self.ctx.host.path(self.path(name)), "rb") as fh:
            return fh.read()

    def read_text(self, name: str) -> str:
        return self.read_bytes(name).decode("utf-8", "replace")

    def read_json(self, name: str) -> Any:
        return json.loads(self.read_bytes(name))

    @property
    def warnings(self) -> List[str]:
        return [w for w in self.manifest.get("warnings", []) if isinstance(w, str)]


def _sha256(path: str) -> Optional[str]:
    h = hashlib.sha256()
    try:
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
    except OSError:
        return None
    return h.hexdigest()


def open_bundle(ctx: Context, home_snapshot: str) -> Bundle:
    """The bundle of a `home` snapshot, after checking every file against `manifest.json`. Anything missing,
    damaged or of another format stops the restore before it changes anything (exit 5)."""
    directory = os.path.join(home_snapshot, BUNDLE_IN_HOME)
    where = ctx.host.path(directory)
    try:
        with open(os.path.join(where, MANIFEST), "rb") as fh:
            manifest = json.loads(fh.read())
    except FileNotFoundError:
        raise VerificationError("no capture bundle in %s (expected %s)" % (home_snapshot, directory))
    except (OSError, ValueError) as exc:
        raise VerificationError("the manifest of the bundle in %s cannot be read: %s" % (directory, exc))
    if not isinstance(manifest, dict) or manifest.get("format") not in READ_FORMATS \
            or not isinstance(manifest.get("files"), dict):
        raise VerificationError("the bundle in %s is not of a format this version reads (%s)"
                                % (directory, ", ".join(map(str, READ_FORMATS))))
    problems = ["%s is not in the manifest" % n for n in REQUIRED_BY_FORMAT[manifest["format"]]
                if n not in manifest["files"]]
    for name, info in sorted(manifest["files"].items()):
        full = os.path.join(where, name)
        if not isinstance(info, dict) or os.path.basename(name) != name:
            problems.append("%s: bad manifest entry" % name)
        elif not os.path.isfile(full):
            problems.append("%s is missing" % name)
        elif os.path.getsize(full) != info.get("size"):
            problems.append("%s has %d bytes, the manifest says %s" % (name, os.path.getsize(full), info.get("size")))
        elif _sha256(full) != info.get("sha256"):
            problems.append("%s does not match its sha256" % name)
    if problems:
        raise VerificationError("the bundle in %s is damaged: %s" % (directory, "; ".join(problems[:5])))
    return Bundle(ctx, directory, manifest)
