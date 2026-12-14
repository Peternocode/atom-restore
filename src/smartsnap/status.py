"""`status` (spec 5.6, E.17): what the last runs did, and which backup disks are where.

Reads `state.json`, the savepoint labels, the configuration and what is connected; changes nothing.
"""
from __future__ import annotations

import argparse
import json
import datetime
from typing import Any, Dict, List

from .blackbox import state_line
from .blockdev import luks_devices
from .context import Context, timer_problem, unit_active, unit_enabled
from .errors import EXIT_OK
from .render import CHECK_TIMER, HANDS_ON, HOLD, SEND_TIMER
from .snapshots import SAVEPOINT, local_snapshots
from .state import STATE_PATH, load_state
from .text import columns, human_size, parse_stored_time, warn

TIMERS = (SEND_TIMER, CHECK_TIMER)


def build_report(ctx: Context) -> Dict[str, Any]:
    state = load_state(ctx.host.path(STATE_PATH))
    present = luks_devices(ctx)
    timers = {}
    for unit in TIMERS:
        answer = unit_enabled(ctx, unit)
        timers[unit] = "unknown" if answer is None else (answer or "disabled")
        if answer and unit_active(ctx, unit) is False:
            timers[unit] = answer + ", NOT running"
    disks = []
    for t in ctx.cfg.targets:
        entry = dict(state["targets"].get(t.luks_uuid, {}))
        entry.update({"name": t.name, "luks_uuid": t.luks_uuid, "connected_as": present.get(t.luks_uuid.lower())})
        last = parse_stored_time(entry.get("last_success"))
        limit = ctx.cfg.check.max_backup_age_days
        entry["old"] = limit if last and ctx.now() - last > datetime.timedelta(days=limit) else None
        disks.append(entry)
    savepoints = sorted({s.stamp for s in local_snapshots(ctx) if s.kind == SAVEPOINT})
    return {"local": state["local"], "savepoints": savepoints, "timers": timers, "disks": disks,
            "held": ctx.host.exists(HOLD), "blackbox": state_line(ctx, ctx.cfg.blackbox.volume)}


def _gib(entry: Dict[str, Any], key: str) -> str:
    return human_size(entry[key]) if isinstance(entry.get(key), int) else "?"


def render_report(report: Dict[str, Any]) -> List[str]:
    local = report["local"]
    lines = ["this machine:"]
    if local.get("last_success"):
        lines.append("  last snapshot  %s, taken by send (bundle %s)" % (local["last_success"], local.get("bundle", "?")))
    else:
        lines.append("  no snapshot taken by send yet")
    lines.append("  savepoints     %s" % (", ".join(report["savepoints"]) if report["savepoints"] else "none"))
    if "pool_used_bytes" in local:
        lines.append("  pool           %s used, %s free" % (_gib(local, "pool_used_bytes"), _gib(local, "pool_free_bytes")))
    lines.append("timers:")
    lines += columns(list(report["timers"].items()), "  ")
    if report["held"]:
        lines.append("  no backup starts by itself while %s is there (%s)" % (HOLD, HANDS_ON))
    lines.append(report["blackbox"])
    lines.append("backup disks:" if report["disks"] else "backup disks: none enrolled")
    for d in report["disks"]:
        where = "connected as %s" % d["connected_as"] if d["connected_as"] else "not connected"
        lines.append("  %s  LUKS %s  %s" % (d["name"], d["luks_uuid"], where))
        if not d.get("last_attempt"):
            lines.append("    never backed up")
            continue
        if d.get("old"):
            lines.append("    OLD: the last backup is more than %d days ago" % d["old"])
        if d.get("last_success"):
            lines.append("    last backup    %s; %d snapshot(s) sent (%d full), %d removed by the retention"
                         % (d["last_success"], d.get("snapshots_sent", 0), d.get("snapshots_full", 0), d.get("snapshots_deleted", 0)))
        if "free_bytes" in d:
            lines.append("    on the disk    %s used, %s free" % (_gib(d, "used_bytes"), _gib(d, "free_bytes")))
        if d.get("last_ok") is False:
            lines.append("    last attempt   %s FAILED: %s" % (d["last_attempt"], d.get("last_error")))
    return lines


def cmd_status(ctx: Context, args: argparse.Namespace) -> int:
    report = build_report(ctx)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print("\n".join(render_report(report)))
        off = timer_problem(ctx, SEND_TIMER) if ctx.cfg.targets else None
        if off:
            warn(off)
    return EXIT_OK
