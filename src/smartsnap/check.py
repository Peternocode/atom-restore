"""`check` (spec 5.6, E.13): what is wrong with the backups, in plain sentences.

Run daily by the check timer (`render.CHECK_TIMER`). It exits 1 when it finds something, so that the unit fails and
systemd's `OnFailure=` sends the notification: the sentences it printed are the last lines of the unit's
log, which is what the notification shows. Each backup disk is judged by its own entry in `state.json`.
"""
from __future__ import annotations

import argparse
import datetime
from typing import List, Optional

from . import NAME
from .context import Context, pool_usage, unit_enabled
from .errors import EXIT_FAILED, EXIT_OK
from .exclude import check_exclusions
from .render import SEND_TIMER
from .state import STATE_PATH, load_state
from .text import human_size

GIB = 1 << 30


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
    """The send timer is not enabled: a backup disk that stays plugged in is never backed up (Q17)."""
    state = unit_enabled(ctx, SEND_TIMER)
    if state == "":  # None: no systemctl, cannot tell
        return f"%s is not enabled, so a backup disk that stays plugged in is not backed up ({NAME} install " \
            "--enable-timers)" % SEND_TIMER
    return None


def check_problems(ctx: Context) -> List[str]:
    cfg = ctx.cfg
    now = ctx.now()
    state = load_state(ctx.host.path(STATE_PATH))
    problems: List[str] = []

    # A snapshot is taken only by `send` (D9), so its age is the age of the backup, judged per disk below.
    timer = timer_problem(ctx)
    if timer:
        problems.append(timer)

    usage = pool_usage(ctx)
    if usage and usage["pool_free_bytes"] < cfg.check.min_free_local_gib * GIB:
        problems.append("only %s are free on %s (the limit is %d GiB)"
                        % (human_size(usage["pool_free_bytes"]), cfg.pool, cfg.check.min_free_local_gib))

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
            problems.append("backup disk %s had only %s free after the last backup (the limit is %d GiB)"
                            % (t.name, human_size(free), cfg.check.min_free_target_gib))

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
