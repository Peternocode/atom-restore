"""B6, the local changes of SELinux (spec 7.6, E.23): the booleans, file contexts, ports and the like that the
person set on the old system live in the policy store, which is not transferred (the rule `policy store`); the
bundle holds them as `semanage export` printed them (`selinux-local.txt`), and this step adds those this system does
not have with `semanage import`. The `-D` lines of the export, which would first delete every local change of a kind,
are left out: the fresh system has local changes of its own (recorded on the base VM image), and they stay.
"""
from __future__ import annotations

import os
from typing import Any, Dict, List

from .bundle import Bundle
from . import bundle as names
from .context import Context, selinux_enabled
from .files import atomic_write
from .parsers import parse_semanage_export
from .progress import Progress, Step

STEP = "B6.selinux"
FILE = names.SELINUX_LOCAL  # in the bundle (E.2)
IMPORT = "selinux-import.txt"  # in the directory of the progress: what is given to `semanage import`


def recorded(bundle: Bundle) -> List[str]:
    """The local changes of the backup; none when the bundle has no export (SELinux off, or an older bundle)."""
    return parse_semanage_export(bundle.read_text(FILE)) if bundle.has(FILE) else []


def here(ctx: Context) -> List[str]:
    return parse_semanage_export(ctx.runner.run(["semanage", "export"]).stdout)


def missing(ctx: Context, old: List[str]) -> List[str]:
    """The local changes of the backup that this system does not have, in the order of the export."""
    if not old or not selinux_enabled(ctx):
        return []
    present = set(here(ctx))
    return [line for line in old if line not in present]


def step(ctx: Context, progress: Progress, bundle: Bundle) -> Step:
    old = recorded(bundle)

    def lines() -> List[str]:
        todo = missing(ctx, old)
        return ["the local changes of SELinux of the backup (semanage import, 7.6):"] + ["  " + x for x in todo] \
            if todo else []

    def apply() -> Dict[str, Any]:
        todo = missing(ctx, old)
        path = os.path.join(progress.directory, IMPORT)
        if not ctx.runner.dry_run:
            atomic_write(ctx.host.path(path), "".join(x + "\n" for x in todo).encode(), 0o600)
        ctx.runner.run(["semanage", "import", "-f", path], mutating=True)
        return {"imported": todo}

    def verify() -> bool:
        return not missing(ctx, old)

    return Step(STEP, lines, apply, verify)
