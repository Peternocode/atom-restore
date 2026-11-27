"""Taking a snapshot (spec 5.3, 5.4, D9, E.12, E.18): capture the system state, then let btrbk act on one group.

There is no `snapshot` command any more. `send` takes the mirror snapshot this way, just before the transfer, and
`savepoint create` takes a savepoint; both run btrbk on the one generated `btrbk.conf`.
"""
from __future__ import annotations

import logging
import sys
from typing import Any, Dict, Optional, Tuple

from .capture import DEFAULT_BUNDLE_DIR, capture_bundle
from .context import Context, pool_usage
from .errors import Failure, PreconditionError
from .render import BTRBK_CONF
from .runner import tail
from .state import STATE_PATH, update_state

log = logging.getLogger("smartsnap")


def stamp(ctx: Context) -> str:
    return ctx.now().strftime("%Y-%m-%dT%H:%M:%SZ")


def require_btrbk_conf(ctx: Context) -> None:
    if not ctx.host.exists(BTRBK_CONF):
        raise PreconditionError("%s does not exist; run `sudo smartsnap install` first" % BTRBK_CONF)


def capture_now(ctx: Context) -> Tuple[str, int, Optional[str]]:
    """Write the capture bundle into `home` (5.4), so that the snapshot about to be taken carries it. Returns
    "written" or "unchanged", the number of warnings, which are printed to stderr, and the name of the booted
    image (the README of the disk names it, E.22)."""
    bundle, written = capture_bundle(ctx, ctx.host.path(DEFAULT_BUNDLE_DIR))
    for w in bundle.warnings:
        print("warning: %s" % w, file=sys.stderr)
    return ("written" if written else "unchanged"), len(bundle.warnings), bundle.image


def btrbk(ctx: Context, verb: str, *filters: str, options: Tuple[str, ...] = ()) -> str:
    """One btrbk command on `btrbk.conf`, limited to a group (`mirror`, `savepoint`) when one is given; `options`
    go before the verb. What btrbk printed is shown; a failure is an error that quotes the end of its output."""
    cmd = ["btrbk", "-c", BTRBK_CONF] + list(options) + [verb] + list(filters)
    res = ctx.runner.run(cmd, mutating=True, check=False)
    if res.stdout.strip():
        print(res.stdout.rstrip())
    if res.returncode != 0:
        raise Failure("btrbk %s failed (exit %d):\n%s" % (" ".join([verb] + list(filters)), res.returncode,
                                                         tail(res.stderr or res.stdout, 8)))
    return res.stdout


def record_local(ctx: Context, started: str, bundle: str, warnings: int) -> None:
    """The mirror snapshot of this run, in the `local` entry of `state.json` (5.6), with the pool usage after it."""
    def mutate(state: Dict[str, Any]) -> None:
        local = state["local"]
        for old in ("last_attempt", "last_ok", "last_error"):  # written by the hourly snapshot before D9
            local.pop(old, None)
        local["last_success"] = started
        local["bundle"] = bundle
        local["warnings"] = warnings
        local.update(pool_usage(ctx))
    update_state(ctx.host.path(STATE_PATH), mutate)

