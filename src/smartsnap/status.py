"""`smartsnap status` (spec 5.6, E.17): what the last runs did, and which backup disks are where.

Reads `state.json`, the configuration and what is connected; changes nothing. The change-rate budget of 5.8
(rates, the date a tier fills up) comes with the measurement of T-ballast.
"""
from __future__ import annotations

import argparse
import json
from typing import Any, Dict, List

from .blockdev import luks_devices
from .context import Context, unit_enabled
from .errors import EXIT_OK
from .state import STATE_PATH, load_state
from .ui import human_size

TIMERS = ("smartsnap-snapshot.timer", "smartsnap-check.timer")


def build_report(ctx: Context) -> Dict[str, Any]:
    state = load_state(ctx.host.path(STATE_PATH))
    present = luks_devices(ctx)
    timers = {}
    for unit in TIMERS:
        answer = unit_enabled(ctx, unit)
        timers[unit] = "unknown" if answer is None else (answer or "disabled")
    disks = []
    for t in ctx.cfg.targets:
        entry = dict(state["targets"].get(t.luks_uuid, {}))
        entry.update({"name": t.name, "luks_uuid": t.luks_uuid, "connected_as": present.get(t.luks_uuid.lower())})
        disks.append(entry)
    return {"local": state["local"], "timers": timers, "disks": disks}


def _gib(entry: Dict[str, Any], key: str) -> str:
    return human_size(entry[key]) if isinstance(entry.get(key), int) else "?"


def render_report(report: Dict[str, Any]) -> List[str]:
    local = report["local"]
    lines = ["snapshots on this machine:"]
    if local.get("last_success"):
        lines.append("  last success   %s (bundle %s)" % (local["last_success"], local.get("bundle", "?")))
    else:
        lines.append("  no successful snapshot recorded yet")
    if local.get("last_ok") is False:
        lines.append("  last attempt   %s FAILED: %s" % (local.get("last_attempt"), local.get("last_error")))
    if "pool_used_bytes" in local:
        lines.append("  pool           %s used, %s free" % (_gib(local, "pool_used_bytes"), _gib(local, "pool_free_bytes")))
    lines.append("timers:")
    for unit, state in report["timers"].items():
        lines.append("  %-26s %s" % (unit, state))
    lines.append("backup disks:" if report["disks"] else "backup disks: none enrolled")
    for d in report["disks"]:
        where = "connected as %s" % d["connected_as"] if d["connected_as"] else "not connected"
        lines.append("  %s  LUKS %s  %s" % (d["name"], d["luks_uuid"], where))
        if not d.get("last_attempt"):
            lines.append("    never backed up")
            continue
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
    return EXIT_OK
