"""`restore path` (spec 6, E.17): bring one file or directory back from a snapshot.

Runs on any Linux with Python 3.9 (D8), against this machine's snapshots or a backup disk opened by hand
(`--backup-root`). Nothing is ever overwritten: what is in the way is first renamed (D7).
"""
from __future__ import annotations

import argparse
import dataclasses
import logging
import os
from typing import List, Optional

from . import NAME
from .context import Context, selinux_enabled, shortage
from .errors import EXIT_OK, Failure, VerificationError
from .snapshots import Snapshot, choose_snapshot, find_snapshots, parse_date, resolve_path
from .text import aside_stamp, shown_time

log = logging.getLogger(NAME)

CONTAINERS_DIR = "/var/lib/containers"


@dataclasses.dataclass
class RestorePlan:
    snapshot: Snapshot
    source: str            # the path inside the snapshot
    dest: str              # where it will be (a path as the program knows it)
    make_dir: Optional[str]  # a directory to create first (--to DIR that does not exist yet)
    aside: Optional[str]   # where what is in the way goes first


def _unused(ctx: Context, base: str) -> str:
    n = 0
    while True:
        candidate = base if n == 0 else "%s-%d" % (base, n)
        if not os.path.lexists(ctx.host.path(candidate)):
            return candidate
        n += 1


def plan_restore(ctx: Context, path: str, date: Optional[str], source: Optional[str], to: Optional[str],
                 backup_root: Optional[str]) -> RestorePlan:
    """Everything that can be established without changing anything. Refuses with the reason."""
    host = ctx.host
    subvolume, rel, full = resolve_path(path)
    snapshots = find_snapshots(ctx, backup_root, source)
    snap = choose_snapshot(snapshots, subvolume, parse_date(date) if date else None)
    src = os.path.join(snap.path, rel) if rel else snap.path
    if not os.path.lexists(host.path(src)):
        raise Failure(f"%s does not exist in the snapshot %s (%s, %s); try an earlier --date, `{NAME} list` shows them"
                      % (full, snap.name, shown_time(snap.taken), snap.location))
    make_dir: Optional[str] = None
    if to:
        if os.path.lexists(host.path(to)) and not os.path.isdir(host.path(to)):
            raise Failure("%s exists and is not a directory" % to)
        if not os.path.isdir(host.path(to)):
            make_dir = to
        dest = os.path.join(to, os.path.basename(full) if rel else snap.subvolume)
    else:
        if not rel:
            raise Failure("a whole subvolume is not restored over itself (that is `restore system`); "
                          "use --to DIR to copy it elsewhere")
        dest = full
        if not os.path.isdir(host.path(os.path.dirname(dest))):
            raise Failure("the directory %s does not exist; restore it first (restore path %s) or use --to"
                          % (os.path.dirname(dest), os.path.dirname(dest)))
    aside = None
    if os.path.lexists(host.path(dest)):
        aside = _unused(ctx, "%s.before-restore.%s" % (dest, aside_stamp(ctx.now())))
    _require_room(ctx, src, make_dir or dest)
    return RestorePlan(snap, src, dest, make_dir, aside)


def _require_room(ctx: Context, src: str, dest: str) -> None:
    """The copy of a snapshot on the same file system shares its extents (`cp --reflink=auto`) and needs next to
    nothing; one from another file system (the backup disk) is copied for real, and its size is held against the
    free space of where it goes, before anything is changed (ADR-0129)."""
    host = ctx.host
    where = os.path.dirname(dest) if not os.path.isdir(host.path(dest)) else dest
    while where not in ("", "/") and not os.path.lexists(host.path(where)):
        where = os.path.dirname(where)
    if os.stat(host.path(src)).st_dev == os.stat(host.path(where or "/")).st_dev:
        return
    out = ctx.runner.run(["du", "-sb", src], what="measuring %s" % src).stdout.split()
    short = shortage(ctx, where or "/", "the copy of %s" % src, int(out[0]) if out and out[0].isdigit() else None,
                     "the file system of %s" % (where or "/"))
    if short:
        raise Failure("%s; free some space or choose --to another place, nothing was changed" % short)


def describe(plan: RestorePlan) -> List[str]:
    snap = plan.snapshot
    lines = ["from:  %s  (%s, %s, %s)" % (plan.source, snap.name, shown_time(snap.taken), snap.location),
             "to:    %s" % plan.dest]
    if plan.make_dir:
        lines.append("       (the directory %s is created)" % plan.make_dir)
    if plan.aside:
        lines.append("       what is there now is renamed to %s first" % plan.aside)
    return lines


def _rootful_containers_running(ctx: Context) -> bool:
    if ctx.euid != 0:
        return False  # as an ordinary user `podman ps` lists that user's containers, not the rootful ones
    try:
        res = ctx.runner.run(["podman", "ps", "-q"], check=False)
    except Failure:
        return False  # no podman
    return res.returncode == 0 and bool(res.stdout.strip())


def execute_restore(ctx: Context, plan: RestorePlan) -> None:
    r = ctx.runner
    host = ctx.host
    if (plan.dest == CONTAINERS_DIR or plan.dest.startswith(CONTAINERS_DIR + "/")) and _rootful_containers_running(ctx):
        raise Failure("rootful containers are running; stop them first (podman stop --all), the files of a running "
                      "container must not be replaced")
    if plan.make_dir:
        r.run(["mkdir", "-p", "--", host.path(plan.make_dir)], mutating=True)
    if plan.aside:
        r.run(["mv", "--", host.path(plan.dest), host.path(plan.aside)], mutating=True)
    try:
        r.run(["cp", "-a", "--reflink=auto", "--", host.path(plan.source), host.path(plan.dest)], mutating=True,
              what="copying %s" % plan.dest)
    except Failure as exc:
        where = "the previous version is at %s" % plan.aside if plan.aside else "nothing was in the way"
        raise Failure("%s\nState: the copy did not finish; %s. Remove what is left at %s before trying again%s."
                      % (exc, where, plan.dest, "; to undo, move the previous version back" if plan.aside else ""))
    if not os.path.lexists(host.path(plan.dest)):
        raise VerificationError("%s is not there after the copy" % plan.dest)
    if selinux_enabled(ctx):
        r.run(["restorecon", "-R", "--", host.path(plan.dest)], mutating=True)


def cmd_restore_path(ctx: Context, args: argparse.Namespace) -> int:
    plan = plan_restore(ctx, args.path, args.date, args.source, args.to, args.backup_root)
    for line in describe(plan):
        print(line)
    if ctx.runner.dry_run:
        print("dry run: nothing was changed")
        return EXIT_OK
    execute_restore(ctx, plan)
    print("restored %s" % plan.dest)
    if plan.aside:
        print("the previous version is at %s; remove it when you no longer need it" % plan.aside)
    return EXIT_OK
