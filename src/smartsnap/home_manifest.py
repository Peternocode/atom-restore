"""The manifest of `home` made by standard tools only (spec 5.9, E.22, ADR-0088): the check of a restore that does
not trust the program (Q29).

`RECIPE` is the whole of the recipe: `sh manifest.sh DIR > FILE` lists every entry of DIR, without entering another
file system or subvolume, with `find`, `sha256sum` and `getfattr`, each part sorted with `LC_ALL=C`; two manifests
are compared with `diff`. The program runs these same bytes at every savepoint, on the savepoint of `home`, and
`send` puts them on the disk as `manifest.sh` beside the manifests, in the tool's directory, so a person checks a copy of `home`
with the text the program used and nothing else of it. T-diff runs it too (E.20).
"""
from __future__ import annotations

import os
from typing import List

from . import NAME
from .context import Context
from .errors import Failure
from .runner import full_disk_note
from .files import publish
from .parsers import SAVEPOINT_SUFFIX

RECIPE_NAME = "manifest.sh"
LOCAL_DIR = f"/var/lib/{NAME}/manifests"   # one per savepoint of `home`, until `savepoint remove`
ON_DISK = f"{NAME}/manifests"              # the same files on the disk, for the savepoints the disk has
SUBVOLUME = "home"                           # `var` and `/etc` are merges by design (7.5, 7.6); not checked so

RECIPE = rf"""#!/bin/sh
# The manifest of a directory tree, by standard tools only ({NAME}, ADR-0088), format 1.
#   sh manifest.sh DIR > FILE      every entry of DIR, not entering another file system or subvolume
#   diff FILE1 FILE2               no output: the two trees are the same
# Each part is sorted by path: entries (path type mode owner group), the targets of links, the sha256 of each
# file, the extended attributes of each entry (ACLs and SELinux labels among them). Times are not listed.
set -eu
cd "$1"
export LC_ALL=C
echo "## {NAME} manifest 1"
echo "## entries: path type mode owner group"
find . -xdev -printf '%p %y %#m %u %g\n' | sort
echo "## links: path -> target"
find . -xdev -type l -printf '%p -> %l\n' | sort
echo "## sha256"
find . -xdev -type f -print0 | sort -z | xargs -0 -r sha256sum --
echo "## xattrs"
find . -xdev -print0 | sort -z | xargs -0 -r getfattr -h -d -m - --
"""


def snapshot_name(stamp: str) -> str:
    """The snapshot of `home` of the savepoint `stamp` (5.9)."""
    return "%s%s.%s" % (SUBVOLUME, SAVEPOINT_SUFFIX, stamp)


def file_name(stamp: str) -> str:
    """Its manifest, by the name of the snapshot."""
    return snapshot_name(stamp) + ".txt"


def make(ctx: Context, snapshot: str, out: str) -> None:
    """Run the recipe on the read-only `snapshot` into `out` (a path of this machine), whole or not at all."""
    part = out + ".part"
    os.makedirs(os.path.dirname(ctx.host.path(out)), exist_ok=True)
    result = ctx.runner.run(["sh", "-c", 'exec sh -c "$1" manifest "$2" > "$3"', "sh", RECIPE,
                             ctx.host.path(snapshot), ctx.host.path(part)],
                            mutating=True, check=False, what="the manifest of %s" % snapshot)
    if result.returncode != 0:
        _remove(ctx, part)
        raise Failure("the manifest of %s was not made: %s" % (snapshot, (result.stderr or "").strip()[-500:])
                      + full_disk_note(result.stderr, os.path.dirname(ctx.host.path(out))))
    if os.path.exists(ctx.host.path(part)):
        publish(ctx.host.path(part), ctx.host.path(out))


def _remove(ctx: Context, path: str) -> None:
    try:
        os.remove(ctx.host.path(path))
    except FileNotFoundError:
        pass


def remove_local(ctx: Context, stamp: str) -> None:
    """`savepoint remove`: the manifest goes with its savepoint."""
    _remove(ctx, os.path.join(LOCAL_DIR, file_name(stamp)))


def local_names(ctx: Context) -> List[str]:
    return [n for n in ctx.host.listdir(LOCAL_DIR) or [] if n.endswith(".txt")]
