"""`smartsnap check` (spec 5.6, E.13): what is wrong with the backups, in plain sentences.

Run daily by `smartsnap-check.timer`. It exits 1 when it finds something, so that the unit fails and
systemd's `OnFailure=` sends the notification: the sentences it printed are the last lines of the unit's
log, which is what the notification shows. Each backup disk is judged by its own entry in `state.json`.
"""
from __future__ import annotations

import argparse
import datetime
from typing import List, Optional

from .context import Context, pool_usage
from .errors import EXIT_FAILED, EXIT_OK, Failure
from .exclude import check_exclusions
from .state import STATE_PATH, load_state

GIB = 1 << 30
SNAPSHOT_TIMER = "smartsnap-snapshot.timer"
LOCAL_MAX_AGE = datetime.timedelta(days=1)  # the snapshot is hourly; a day without a success is a problem


def _parse(stamp: Optional[str]) -> Optional[datetime.datetime]:
    if not stamp:
        return None
    try:
        return datetime.datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
    except ValueError:
        return None


def _age(delta: datetime.timedelta) -> str:
    hours = int(delta.total_seconds() // 3600)
    return "%d day(s)" % (hours // 24) if hours >= 48 else "%d hour(s)" % hours


def timer_problem(ctx: Context) -> Optional[str]:
    """The hourly timer is not enabled: nothing takes snapshots (the state after `install` disabled the old one)."""
    try:
        res = ctx.runner.run(["systemctl", "is-enabled", SNAPSHOT_TIMER], check=False)
    except Failure:
        return None  # no systemctl: cannot tell
    if res.returncode != 0 or not res.stdout.strip().startswith("enabled"):
        return "%s is not enabled, so nothing takes the hourly snapshots (smartsnap install --enable-timers)" \
            % SNAPSHOT_TIMER
    return None


def check_problems(ctx: Context) -> List[str]:
    cfg = ctx.cfg
    now = ctx.now()
    state = load_state(ctx.host.path(STATE_PATH))
    problems: List[str] = []

    local = state["local"]
    last = _parse(local.get("last_success"))
    if last is None:
        problems.append("no successful local snapshot is recorded yet")
    elif now - last > LOCAL_MAX_AGE:
        problems.append("the last successful local snapshot is %s old; the hourly one is expected" % _age(now - last))
    if local.get("last_ok") is False:
        problems.append("the last snapshot attempt failed: %s" % (local.get("last_error") or "no reason recorded"))
    timer = timer_problem(ctx)
    if timer:
        problems.append(timer)

    usage = pool_usage(ctx)
    if usage and usage["pool_free_bytes"] < cfg.check.min_free_local_gib * GIB:
        problems.append("only %.1f GiB are free on %s (the limit is %d GiB)"
                        % (usage["pool_free_bytes"] / GIB, cfg.pool, cfg.check.min_free_local_gib))

    if not cfg.targets:
        problems.append("no backup disk is enrolled: the snapshots exist only on this machine")
    for t in cfg.targets:
        entry = state["targets"].get(t.luks_uuid, {})
        last = _parse(entry.get("last_success"))
        if last is None:
            problems.append("backup disk %s (%s) has never been backed up" % (t.name, t.luks_uuid))
        elif now - last > datetime.timedelta(days=cfg.check.max_backup_age_days):
            problems.append("backup disk %s: the last backup is %s old (the limit is %d days)"
                            % (t.name, _age(now - last), cfg.check.max_backup_age_days))
        free = entry.get("free_bytes")
        if isinstance(free, int) and free < cfg.check.min_free_target_gib * GIB:
            problems.append("backup disk %s had only %.1f GiB free after the last backup (the limit is %d GiB)"
                            % (t.name, free / GIB, cfg.check.min_free_target_gib))

    problems += check_exclusions(ctx)
    return problems


def cmd_check(ctx: Context, args: argparse.Namespace) -> int:
    problems = check_problems(ctx)
    if not problems:
        print("check: nothing to report")
        return EXIT_OK
    for p in problems:
        print("problem: %s" % p)
    print("check: %d problem(s)" % len(problems))
    return EXIT_FAILED  # a failing unit is what triggers the notification
