"""`smartsnap snapshot` (spec 5.5, E.12): capture the system state, then take the local snapshots.

This is what the hourly timer runs. It does not touch the backup disk; `send` does that when the
disk is there.
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
from typing import Any, Dict, Optional

from .capture import capture_bundle
from .context import Context
from .errors import EXIT_OK, Failure, PreconditionError, SmartsnapError
from .render import CONFIG_DIR
from .runner import tail
from .state import STATE_PATH, update_state

log = logging.getLogger("smartsnap")

LOCAL_CONF = os.path.join(CONFIG_DIR, "btrbk-local.conf")


def _stamp(ctx: Context) -> str:
    return ctx.now().strftime("%Y-%m-%dT%H:%M:%SZ")


def pool_usage(ctx: Context) -> Dict[str, int]:
    """Used and free bytes of the pool, as the file system reports them (approximate on btrfs)."""
    try:
        st = os.statvfs(ctx.host.path(ctx.cfg.pool))
    except OSError:
        return {}
    return {"pool_used_bytes": (st.f_blocks - st.f_bfree) * st.f_frsize, "pool_free_bytes": st.f_bavail * st.f_frsize}


def record_local(ctx: Context, started: str, error: Optional[str], bundle: Optional[str], warnings: int) -> None:
    """Write the result of this run to `state.json`. The last success is kept when this run failed."""
    def mutate(state: Dict[str, Any]) -> None:
        local = state["local"]
        local["last_attempt"] = started
        local["last_ok"] = error is None
        local["last_error"] = error
        if error is None:
            local["last_success"] = started
            local["bundle"] = bundle
            local["warnings"] = warnings
        local.update(pool_usage(ctx))
    update_state(ctx.host.path(STATE_PATH), mutate)


def cmd_snapshot(ctx: Context, args: argparse.Namespace) -> int:
    if not ctx.host.exists(LOCAL_CONF):
        raise PreconditionError("%s does not exist; run `smartsnap install` first" % LOCAL_CONF)
    dry = ctx.runner.dry_run
    started = _stamp(ctx)
    try:
        bundle, written = capture_bundle(ctx, ctx.host.path(args.bundle_dir))
        # In a dry run `btrbk dryrun` shows what `run` would do and changes nothing.
        res = ctx.runner.run(["btrbk", "-c", LOCAL_CONF, "dryrun" if dry else "run"], mutating=not dry, check=False)
        if res.returncode != 0:
            raise Failure("btrbk failed (exit %d):\n%s" % (res.returncode, tail(res.stderr or res.stdout, 8)))
    except (SmartsnapError, OSError) as exc:
        if not dry:
            try:
                record_local(ctx, started, str(exc), None, 0)
            except (SmartsnapError, OSError) as record_exc:  # the original error is the one to report
                log.warning("could not record the failure in %s: %s", STATE_PATH, record_exc)
        raise
    for w in bundle.warnings:
        print("warning: %s" % w, file=sys.stderr)
    verb = "would write" if dry else ("written" if written else "unchanged")
    print("capture bundle: %s (%d files, %d warnings)" % (verb, len(bundle.files), len(bundle.warnings)))
    if res.stdout.strip():
        print(res.stdout.rstrip())
    if dry:
        print("dry run: nothing was changed")
    else:
        record_local(ctx, started, None, "written" if written else "unchanged", len(bundle.warnings))
        print("snapshot: done")
    return EXIT_OK
