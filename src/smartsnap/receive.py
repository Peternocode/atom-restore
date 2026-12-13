"""The receive of `restore system` that did not finish: recorded before it begins, measured and cleared before the
next one (ADR-0129)."""
from __future__ import annotations

import os
from typing import Optional

from .context import tree_bytes, Context, subvolume_info
from .errors import Failure
from .text import aside_stamp, warn
from .progress import Progress

RECEIVING = "receiving"  # in the state: the paths a `btrfs receive` of this restore began into (ADR-0129)


def begin_receive(progress: Progress, path: str) -> None:
    """Recorded before the stream starts, so that a later run knows an unfinished subvolume at `path` is this
    program's own and not something of the person's."""
    paths = progress.state.setdefault(RECEIVING, [])
    if path not in paths:
        paths.append(path)
        progress.save()


def own_unfinished(ctx: Context, progress: Progress, path: str) -> bool:
    """True when `path` is a subvolume this restore began to receive into and that has no `Received UUID`: its own
    incomplete receive, which is cut in the middle of its files (ADR-0129, item 5)."""
    if path not in progress.state.get(RECEIVING, []) or not os.path.lexists(ctx.host.path(path)):
        return False
    info = subvolume_info(ctx.runner, path)
    return bool(info) and info.get("Received UUID", "-") == "-"


def unfinished_size(ctx: Context, progress: Progress, path: str) -> Optional[int]:
    """The bytes of the program's own unfinished receive at `path`, or None when there is none."""
    if not own_unfinished(ctx, progress, path):
        return None
    return tree_bytes(ctx, path, "measuring the unfinished receive") or 0


def clear_unfinished(ctx: Context, progress: Progress, path: str) -> Optional[str]:
    """Whatever is at `path` before a receive begins: the program's own unfinished receive is deleted; anything else
    that is there is moved aside (`.interrupted.<time>`), and so is the own one when the deletion fails (a full file
    system may refuse it). Returns where it was moved to, or None."""
    if not os.path.lexists(ctx.host.path(path)):
        return None
    if own_unfinished(ctx, progress, path):
        try:
            ctx.runner.run(["btrfs", "subvolume", "delete", path], mutating=True)
            print("Deleted the unfinished receive of an earlier run: %s" % path)
            return None
        except Failure as exc:
            warn("could not delete the unfinished receive %s (%s); it is moved aside" % (path, str(exc).splitlines()[0]))
    aside = "%s.interrupted.%s" % (path, aside_stamp(ctx.now()))
    ctx.runner.run(["mv", "-T", path, aside], mutating=True)
    warn("the unfinished receive was moved aside to %s; it holds space, and `sudo btrfs subvolume delete %s` removes it"
         % (aside, aside))
    return aside
