"""`restore system --abandon`: end a restore that will not be continued (spec 7.2, E.21, ADR-0119).

It needs no backup disk and no passphrase. It says what the recorded steps changed on this system and how to take it
back (abandoning undoes nothing), asks once, removes the entry of the continuation of the booted deployment and the
copy of the tool, and moves the restore's directory of the pool aside so that a new restore starts clean and what was
recorded stays to be read.
"""
from __future__ import annotations

import json
import os
from typing import Any, Callable, Dict, Optional

from .context import Context
from .errors import EXIT_OK, Declined, PreconditionError
from .continuation import remove_continuation
from .progress import Progress, record_directory
from .text import aside_stamp
from . import wayback

STEP_TEXT = {
    "A0": "a copy of the system as it was is pinned in the boot menu (it stays until you unpin it)",
    "A3": "the image was changed: a deployment was staged",
    "A4": "packages were layered: a deployment was staged",
    "A5": "kernel arguments were added: a deployment was staged",
    "A6": "the computer restarted after phase A",
    "B1": "the snapshot of home was received into the pool",
    "B2": "a writable copy of it, home.restored, was made",
    "B4": "the excluded subvolumes were recreated in it",
    "B5": "home was exchanged for the restored one",
    "B6": "/etc, the accounts and the identity were transferred",
    "B7": "var was received and exchanged for the restored one",
    "B8": "the lines of fstab were checked",
    "B9": "the restart after phase B was checked",
    "C1": "the labels of var were set",
    "C2": "system Flatpaks were installed",
    "C5": "the report of phase C was printed",
}


def _read(real: str) -> Optional[Dict[str, Any]]:
    """state.json of the record, or None when it cannot be read: it is not a reason to keep the restore alive."""
    try:
        with open(os.path.join(real, "state.json"), encoding="utf-8") as fh:
            state = json.load(fh)
    except (OSError, ValueError):
        return None
    return state if isinstance(state, dict) and isinstance(state.get("steps"), dict) else None


def _half_exchange(state: Dict[str, Any]) -> Optional[str]:
    """The exchange of `home` or `var` that was begun (its ids are recorded before anything moves) and not finished:
    the move may be made and the old one not yet renamed, so the restore must be run again to finish it."""
    for name, step in (("home", "B5"), ("var", "B7")):
        if state.get("exchange_" + name) and step not in state["steps"]:
            return name
    return None


def cmd_abandon(ctx: Context, ask: Callable[[str], bool]) -> int:
    found = record_directory(ctx)
    if found is None:
        print("There is no restore in progress; nothing to abandon.")
        return EXIT_OK
    real, shown = found
    state = _read(real)
    if state is not None:
        half = _half_exchange(state)
        if half:
            raise PreconditionError("the exchange of %s was begun and is not finished; abandoning now could leave it cut "
                                    "in two: run the same restore command again to finish it, then abandon" % half)
    progress = Progress(ctx, os.path.dirname(shown))
    progress.state = state or {}
    if state is None:
        print("The record of the restore (%s) cannot be read, so what it did is not known; the lines below are general." % shown)
    else:
        print("The restore of %s recorded these steps; they stay as they are:" % str(state.get("started", ""))[:10])
        for step in sorted(state["steps"]):
            print("  %s  %s" % (step, STEP_TEXT.get(step, "recorded")))
    for line in wayback.return_lines(ctx, progress):
        print(line)
    wayback.say_unrecorded_copies(ctx, progress)
    if ctx.runner.dry_run:
        print("(dry run: nothing changed)")
        return EXIT_OK
    if not ask("Abandon this restore? The changes made stay."):
        raise Declined("nothing was changed; the restore can be continued")
    remove_continuation(ctx, progress)
    suffix = ".abandoned-%s" % aside_stamp(ctx.now())
    os.rename(real, real + suffix)
    print("Abandoned. The record is kept in %s; a new restore starts clean." % (shown + suffix))
    return EXIT_OK
