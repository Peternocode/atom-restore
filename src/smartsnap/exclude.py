"""Exclusions: a directory becomes a nested subvolume, which snapshots skip (spec 5.7, E.9)."""
from __future__ import annotations

import argparse
import collections
import dataclasses
import logging
import os
import shlex
import stat as statmod
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple

from . import NAME
from .activity import activity
from .config import Exclude, update_config
from .context import tree_bytes, Context, is_subvolume, mv_has_exchange, shortage
from .errors import EXIT_OK, Declined, Failure, ProgramError, VerificationError
from .fstree import compare_trees, walk_tree
from .parsers import (nested_subvolumes, parse_findmnt, parse_lsattr_nocow, parse_lsattr_recursive,
                      parse_subvolume_list, unescape_mountinfo)
from .runner import tail
from .text import aside_stamp, columns, human_size, warn
from .ui import confirm

log = logging.getLogger(NAME)

NEW_SUFFIX = f".{NAME}-new"


@dataclasses.dataclass
class ExcludePlan:
    path: str          # the directory, resolved
    subvolume: str     # the configured subvolume it lies in
    mountpoint: str    # where that subvolume is mounted
    new_path: str      # sibling that receives the new subvolume, and afterwards the old directory
    nocow: bool
    copy_bytes: int = 0  # data that is really copied (no-CoW only; a reflink copies nothing)
    external_links: List[str] = dataclasses.field(default_factory=list)  # files with a hard link outside



def record_exclude(config_path: str, path: str, nocow: bool) -> bool:
    """Record the exclusion in config.json (5.7); False if it is already there."""
    added = []

    def change(cfg):
        if any(e.path == path for e in cfg.excludes):
            return None
        added.append(path)
        return dataclasses.replace(cfg, excludes=cfg.excludes + [Exclude(path, nocow)])
    update_config(config_path, change)
    return bool(added)

def mounts_under(path: str, mountinfo: str = "/proc/self/mountinfo") -> List[str]:
    """Mount points at or below `path`. `cp -a` would walk into them and copy another file system's content."""
    prefix = path.rstrip("/") + "/"
    try:
        with open(mountinfo, "r", encoding="utf-8", errors="replace") as fh:
            lines = fh.read().splitlines()
    except OSError as exc:
        raise Failure("cannot read %s, so mount points under %s cannot be ruled out: %s" % (mountinfo, path, exc))
    found = []
    for line in lines:
        fields = line.split(" ")
        if len(fields) < 5:
            continue
        mp = unescape_mountinfo(fields[4])
        if mp == path or mp.startswith(prefix):
            found.append(mp)
    return found


def external_hardlinks(path: str) -> List[str]:
    """Files whose link count is larger than the number of their names inside the tree (a name lies outside).

    Hard links cannot cross subvolumes: after the move such a file is an independent copy.
    """
    names: Dict[Tuple[int, int], List[str]] = {}
    links: Dict[Tuple[int, int], int] = {}
    with activity("looking for hard links in %s" % path, "entries") as act:
        tree = walk_tree(path, act.add)
    for rel, full in tree.items():
        st = os.lstat(full)
        if statmod.S_ISDIR(st.st_mode) or st.st_nlink < 2:
            continue
        key = (st.st_dev, st.st_ino)
        names.setdefault(key, []).append(rel)
        links[key] = st.st_nlink
    return sorted(sorted(n)[0] for key, n in names.items() if len(n) < links[key])


def files_without_nocow(runner: Any, root: str) -> List[str]:
    """Regular files below `root` that lack the no-CoW flag."""
    res = runner.run(["lsattr", "-R", "--", root], check=False)
    entries = parse_lsattr_recursive(res.stdout)
    if res.returncode != 0 and not entries:
        raise Failure("cannot read the attributes of %s: %s" % (root, tail(res.stderr, 1)))
    return sorted(p for flags, p in entries
                  if "C" not in flags and os.path.isfile(p) and not os.path.islink(p))


def open_files_under(path: str, proc: str = "/proc") -> List[Tuple[int, str, str]]:
    """Processes using `path`: (pid, command, file).

    A working directory, the executable, an open file or a mapped file (`maps`) inside the path counts:
    a program that loaded a library from it and closed the descriptor still runs from the old files.
    """
    prefix = path.rstrip("/") + "/"
    found: List[Tuple[int, str, str]] = []
    try:
        pids = sorted(int(e) for e in os.listdir(proc) if e.isdigit())
    except OSError:
        return found
    for pid in pids:
        if pid == os.getpid():
            continue
        base = os.path.join(proc, str(pid))
        links = [os.path.join(base, "cwd"), os.path.join(base, "exe")]
        try:
            links += [os.path.join(base, "fd", fd) for fd in os.listdir(os.path.join(base, "fd"))]
        except OSError:
            pass
        hit = None
        for link in links:
            try:
                target = os.readlink(link)
            except OSError:
                continue
            if target.endswith(" (deleted)"):
                target = target[:-len(" (deleted)")]
            if target == path or target.startswith(prefix):
                hit = target
                break
        if hit is None:
            try:
                with open(os.path.join(base, "maps"), "r", encoding="utf-8", errors="replace") as fh:
                    for line in fh:
                        parts = line.rstrip("\n").split(None, 5)
                        if len(parts) == 6:
                            mapped = parts[5]
                            if mapped.endswith(" (deleted)"):
                                mapped = mapped[:-len(" (deleted)")]
                            if mapped == path or mapped.startswith(prefix):
                                hit = mapped
                                break
            except OSError:
                pass
        if hit is not None:
            try:
                with open(os.path.join(base, "comm")) as fh:
                    comm = fh.read().strip()
            except OSError:
                comm = "?"
            found.append((pid, comm, hit))
    return found


def _place(ctx: Context, real: str, mountinfo: str) -> Tuple[Any, str]:
    """The mount and the backed-up subvolume that hold the directory `real`; neither may start at it."""
    if not mv_has_exchange(ctx.runner):
        raise Failure("this mv has no --exchange option (a recent coreutils is needed); "
                      "the exchange of the two directories cannot be done")
    res = ctx.runner.run(["findmnt", "-J", "-T", real])
    mounts = parse_findmnt(res.stdout)
    if not mounts:
        raise Failure("cannot find the mount of %s" % real)
    mount = mounts[0]
    subvol = (mount.options.get("subvol") or "").lstrip("/")
    if mount.fstype != "btrfs" or subvol not in ctx.cfg.subvolumes:
        raise Failure("%s is not inside one of the backed-up subvolumes (%s)" % (real, ", ".join(ctx.cfg.subvolumes)))
    # Not os.path.ismount(): on btrfs every subvolume root has its own st_dev, so it would call an existing
    # nested subvolume a mount point and refuse the case below that only records it (seen on the host).
    if real == mount.target or real in mounts_under(real, mountinfo):
        raise Failure("%s is a mount point or the root of a subvolume" % real)
    return mount, subvol


def _refuse_unmovable(ctx: Context, real: str, mount: Any, subvol: str, proc: str, mountinfo: str, verb: str) -> None:
    """A copy of `real` cannot replace it: a subvolume or another file system inside, or a program using it."""
    res = ctx.runner.run(["btrfs", "subvolume", "list", "-o", real], check=False)
    if res.returncode != 0:
        raise Failure("cannot look for nested subvolumes in %s: %s" % (real, tail(res.stderr, 1)))
    # `list -o` lists every subvolume directly below the one that holds `real`, not only those inside it
    # (seen on the host): keep those under the directory, by their path from the top level
    inside = "%s/%s/" % (subvol, os.path.relpath(real, mount.target))
    nested = [s for s in parse_subvolume_list(res.stdout) if (s.path + "/").startswith(inside)]
    if nested:
        raise Failure("%s contains nested subvolumes (%s); deal with them one by one"
                      % (real, ", ".join(s.path for s in nested[:3])))
    mounted = mounts_under(real, mountinfo)
    if mounted:
        raise Failure("%s contains mount points (%s); the copy would take other file systems with it. "
                      "Unmount them or %s a directory that has none" % (real, ", ".join(mounted[:3]), verb))
    busy = open_files_under(real, proc)
    if busy:
        raise Failure("%s is in use; close the programs first:\n  %s" % (
            real, "\n  ".join("%d %s: %s" % b for b in busy[:5])))


def _require_space(ctx: Context, real: str, why: str) -> int:
    """The size of a directory that is about to be copied for real, refused when it does not fit."""
    size = tree_bytes(ctx, real, "measuring %s" % real)
    if size is None:
        raise Failure("cannot read the size of %s from du" % real)
    short = shortage(ctx, real, why, int(size * 1.1), "the file system")
    if short:
        raise Failure(short)
    return size


def plan_exclude(ctx: Context, path: str, nocow: bool, proc: str = "/proc",
                 mountinfo: str = "/proc/self/mountinfo") -> Optional[ExcludePlan]:
    """Check everything that can be checked without changing anything. None: already a subvolume."""
    p = os.path.abspath(path)
    if not os.path.lexists(p):
        raise Failure("no such directory: %s" % p)
    if os.path.islink(p):
        raise Failure("%s is a symbolic link; give the real directory" % p)
    if not os.path.isdir(p):
        raise Failure("%s is not a directory" % p)
    real = os.path.realpath(p)
    if not mv_has_exchange(ctx.runner):
        raise Failure("this mv has no --exchange option (a recent coreutils is needed); "
                      "the exchange of the two directories cannot be done")
    mount, subvol = _place(ctx, real, mountinfo)
    if is_subvolume(ctx.runner, real):
        return None
    walk = os.path.dirname(real)
    while walk.startswith(mount.target.rstrip("/") + "/") and walk != mount.target:
        if is_subvolume(ctx.runner, walk):
            raise Failure("%s lies inside the nested subvolume %s, which is already outside the snapshots" % (real, walk))
        walk = os.path.dirname(walk)
    _refuse_unmovable(ctx, real, mount, subvol, proc, mountinfo, "exclude")
    new_path = real + NEW_SUFFIX
    if os.path.lexists(new_path):
        if not os.path.islink(new_path) and is_subvolume(ctx.runner, new_path):
            raise Failure("%s exists and is a subvolume: the unfinished copy of an interrupted run. The original "
                          "is untouched; remove the copy with: btrfs subvolume delete %s" % (new_path, new_path))
        raise Failure(f"%s exists and is not a subvolume, so it is not a copy made by {NAME}; rename or remove "
                      "it, then run again. Nothing was changed." % new_path)
    copy_bytes = 0
    if nocow:
        # A no-CoW directory cannot share extents with CoW files (cloning into it fails with EINVAL,
        # measured 2026-11-15), so the data is copied for real and needs the space.
        copy_bytes = _require_space(ctx, real, "--nocow copies the data for real and")
    return ExcludePlan(real, subvol, mount.target, new_path, nocow, copy_bytes, external_hardlinks(real))


def exclude_steps(plan: ExcludePlan, keep_old: bool, stamp: str) -> Dict[str, List[str]]:
    """The commands of an exclusion by name, in the order they run; the dry-run report prints the same."""
    steps: Dict[str, List[str]] = {"create": ["btrfs", "subvolume", "create", plan.new_path]}
    if plan.nocow:
        steps["nocow"] = ["chattr", "+C", plan.new_path]  # before the copy: new files inherit the flag
    # A normal exclusion clones the extents (instant, no extra space). A no-CoW one cannot: see plan_exclude.
    steps["copy"] = ["cp", "-a", "--reflink=never" if plan.nocow else "--reflink=always", "--",
                     plan.path + "/.", plan.new_path + "/"]
    steps["exchange"] = ["mv", "-T", "--exchange", plan.new_path, plan.path]
    steps["sync"] = ["sync", "-f", plan.path]
    if keep_old:
        steps["finish"] = ["mv", "-T", plan.new_path, "%s.before-exclude.%s" % (plan.path, stamp)]
    else:
        steps["finish"] = ["rm", "-rf", "--one-file-system", "--", plan.new_path]
    return steps


def _check_copy(path: str, new_path: str, kind: str, remove: str, proc: str,
                lacking: Optional[Callable[[], List[str]]] = None) -> None:
    """The last checks before the exchange: the copy is the same, and nothing started using the original."""
    drop = "%s %s" % (remove, new_path)
    try:
        with activity("comparing the copy with %s" % path, "entries") as act:
            diffs = compare_trees(path, new_path, seen=act.add)
    except OSError as exc:  # a file vanished or became unreadable during the walk
        raise VerificationError("the copy could not be compared with the original (%s); nothing was exchanged or "
                                "removed. The copy is %s %s; remove it with: %s" % (exc, kind, new_path, drop))
    if lacking is not None and not diffs:
        diffs = ["not no-CoW: %s" % rel for rel in lacking()[:10]]
    if diffs:
        raise VerificationError(
            "the copy differs from the original, nothing was exchanged or removed.\n"
            "  original: %s\n  copy (%s): %s\n  differences:\n    %s"
            % (path, kind, new_path, "\n    ".join(diffs)))
    busy = open_files_under(path, proc)
    if busy:
        raise Failure("%s became busy during the copy, so nothing was exchanged or removed:\n  %s\n"
                      "The copy is %s %s; remove it with: %s"
                      % (path, "\n  ".join("%d %s: %s" % b for b in busy[:5]), kind, new_path, drop))


def _changed_since(old: str, new: str) -> List[str]:
    """How the old directory differs from what replaced it: written between the copy and the exchange."""
    try:
        with activity("comparing %s with the old directory once more" % new, "entries") as act:
            return compare_trees(old, new, seen=act.add)
    except OSError as exc:
        return ["the comparison itself failed: %s" % exc]


def execute_exclude(ctx: Context, plan: ExcludePlan, keep_old: bool, proc: str = "/proc") -> None:
    """Create, fill, verify, exchange. The original directory is removed only after every check passed.

    The copy of a large directory takes time, and a program may start using the directory meanwhile. Two
    checks close that window: the directory is checked for use again right before the exchange, and after
    the exchange the old directory is compared with the new subvolume once more before it is removed.
    """
    r = ctx.runner
    stamp = aside_stamp(ctx.now())
    steps = exclude_steps(plan, keep_old, stamp)
    for name in ("create", "nocow", "copy"):
        if name not in steps:
            continue
        r.run(steps[name], mutating=True, what="copying %s" % plan.path if name == "copy" else None)
        if name == "nocow" and not parse_lsattr_nocow(r.run(["lsattr", "-d", plan.new_path]).stdout):
            raise VerificationError("the no-CoW flag was not set on %s; nothing was copied" % plan.new_path)
    lacking = (lambda: files_without_nocow(r, plan.new_path)) if plan.nocow else None
    _check_copy(plan.path, plan.new_path, "the new subvolume", "btrfs subvolume delete", proc, lacking)
    r.run(steps["exchange"], mutating=True)
    if not is_subvolume(r, plan.path) or is_subvolume(r, plan.new_path):
        raise VerificationError("after the exchange %s is not the new subvolume; the old directory is at %s"
                                % (plan.path, plan.new_path))
    if plan.nocow and not parse_lsattr_nocow(r.run(["lsattr", "-d", plan.path]).stdout):
        raise VerificationError("after the exchange %s has lost the no-CoW flag; the old directory is at %s"
                                % (plan.path, plan.new_path))
    # From here on the exclusion is in effect and the old directory waits at new_path. A failure must say
    # so: the next run would otherwise find new_path and take it for an unfinished copy.
    old = plan.new_path
    try:
        r.run(steps["sync"], mutating=True)
        if record_exclude(ctx.config_path, plan.path, plan.nocow):
            log.info("recorded in %s", ctx.config_path)
    except (ProgramError, OSError) as exc:
        raise Failure("%s\n%s is now an excluded subvolume, but the exclusion is not recorded in %s. "
                      "The old directory, with the original data, is at %s. Fix the cause, then run "
                      f"`sudo {NAME} exclude add %s` again to record it, and remove the old directory yourself "
                      "(rm -rf --one-file-system %s) once you are sure the new one is complete."
                      % (exc, plan.path, ctx.config_path, old, plan.path, old))
    if os.path.islink(old) or not os.path.isdir(old):
        raise VerificationError("%s is not the old directory; not removing anything" % old)
    if not keep_old:  # nothing is removed with --keep-old, so there is nothing to protect
        changed = _changed_since(old, plan.path)
        if changed:
            raise VerificationError(
                "the old directory differs from the new subvolume, so it was not removed: something changed "
                "between the copy and the exchange. The exclusion is in effect and recorded; the old directory, "
                "with the original data, is at %s. Copy what is missing into %s, then remove it yourself "
                "(rm -rf --one-file-system %s).\n  differences:\n    %s"
                % (old, plan.path, old, "\n    ".join(changed)))
    # remove it, or rename it with --keep-old
    r.run(steps["finish"], mutating=True, what=None if keep_old else "removing the old directory %s" % old)


@dataclasses.dataclass
class RemovePlan:
    path: str            # the recorded directory, resolved
    new_path: str = ""   # sibling that receives the plain directory, and afterwards the old subvolume
    copy_bytes: int = 0  # data that is really copied (no-CoW only)


def forget_exclude(config_path: str, path: str) -> None:
    """Drop the record of the exclusion from config.json (5.7)."""
    def change(cfg):
        return dataclasses.replace(cfg, excludes=[e for e in cfg.excludes if e.path != path])
    update_config(config_path, change)


def plan_remove(ctx: Context, path: str, proc: str = "/proc",
                mountinfo: str = "/proc/self/mountinfo") -> RemovePlan:
    """Check everything without changing anything. No `new_path`: there is only the record to drop."""
    assert ctx.cfg is not None
    real = os.path.realpath(os.path.abspath(path))
    if not any(e.path == real for e in ctx.cfg.excludes):
        raise Failure(f"{real} is not a recorded exclusion; `{NAME} exclude list` shows them")
    if not os.path.isdir(real) or not is_subvolume(ctx.runner, real):
        return RemovePlan(real)
    mount, subvol = _place(ctx, real, mountinfo)
    _refuse_unmovable(ctx, real, mount, subvol, proc, mountinfo, "choose")
    new_path = real + NEW_SUFFIX
    if os.path.lexists(new_path):
        raise Failure("%s exists, perhaps the unfinished copy of an interrupted run; %s is untouched. Rename or "
                      "remove it, then run again. Nothing was changed." % (new_path, real))
    # A no-CoW file cannot be cloned into an ordinary one, so such a directory is copied for real
    copy_bytes = 0
    if parse_lsattr_nocow(ctx.runner.run(["lsattr", "-d", real]).stdout):
        copy_bytes = _require_space(ctx, real, "the no-CoW data is copied for real and")
    return RemovePlan(real, new_path, copy_bytes)


def remove_steps(plan: RemovePlan) -> Dict[str, List[str]]:
    """The commands of a removal by name, in the order they run; the dry-run report prints the same."""
    steps: Dict[str, List[str]] = {}
    steps["create"] = ["mkdir", "--", plan.new_path]
    steps["copy"] = ["cp", "-a", "--reflink=auto", "--", plan.path + "/.", plan.new_path + "/"]
    steps["exchange"] = ["mv", "-T", "--exchange", plan.new_path, plan.path]
    steps["sync"] = ["sync", "-f", plan.path]
    steps["finish"] = ["rm", "-rf", "--one-file-system", "--", plan.new_path]
    return steps


def execute_remove(ctx: Context, plan: RemovePlan, proc: str = "/proc") -> None:
    """The reverse of execute_exclude, with the same checks: the subvolume goes only after all of them."""
    r = ctx.runner
    steps = remove_steps(plan)
    r.run(steps["create"], mutating=True)
    r.run(steps["copy"], mutating=True, what="copying %s" % plan.path)
    _check_copy(plan.path, plan.new_path, "the new directory", "rm -rf --one-file-system", proc)
    r.run(steps["exchange"], mutating=True)
    old = plan.new_path
    if is_subvolume(r, plan.path) or not is_subvolume(r, old):
        raise VerificationError("after the exchange %s is not the plain directory; the subvolume is at %s"
                                % (plan.path, old))
    try:
        r.run(steps["sync"], mutating=True)
        forget_exclude(ctx.config_path, plan.path)
    except (ProgramError, OSError) as exc:
        raise Failure("%s\n%s is a plain directory now, but it is still recorded in %s. The old subvolume is at "
                      f"%s. Fix the cause, run `sudo {NAME} exclude remove %s` again, and remove the old subvolume "
                      "yourself (rm -rf --one-file-system %s)."
                      % (exc, plan.path, ctx.config_path, old, plan.path, old))
    changed = _changed_since(old, plan.path)
    if changed:
        raise VerificationError(
            "the old subvolume differs from the new directory, so it was not removed: something changed between "
            "the copy and the exchange. The exclusion is removed; the old subvolume is at %s. Copy what is missing "
            "into %s, then remove it yourself (rm -rf --one-file-system %s).\n  differences:\n    %s"
            % (old, plan.path, old, "\n    ".join(changed)))
    r.run(steps["finish"], mutating=True, what="removing the old subvolume %s" % old)


def cmd_exclude_remove(ctx: Context, args: argparse.Namespace) -> int:
    plan = plan_remove(ctx, args.path)
    if not plan.new_path:
        if ctx.runner.dry_run:
            print("%s is not a subvolume; only its record in %s would be removed" % (plan.path, ctx.config_path))
            return EXIT_OK
        forget_exclude(ctx.config_path, plan.path)
        print("%s is not a subvolume; removed its record from %s" % (plan.path, ctx.config_path))
        leftover = plan.path + NEW_SUFFIX
        if os.path.isdir(leftover):
            warn("%s is probably left from a run that stopped; compare it with %s, then remove it yourself "
                 "(rm -rf --one-file-system %s)." % (leftover, plan.path, leftover))
        return EXIT_OK
    print("stop excluding %s" % plan.path)
    if plan.copy_bytes:
        print("note: %s is no-CoW, so %s are copied for real; this takes time and space"
              % (plan.path, human_size(plan.copy_bytes)))
    for cmd in remove_steps(plan).values():
        print("  " + shlex.join(cmd))
    if ctx.runner.dry_run:
        print("dry run: nothing was changed")
        return EXIT_OK
    execute_remove(ctx, plan)
    print("done: %s is a plain directory again; its content goes into the snapshots from the next one on." % plan.path)
    return EXIT_OK


STEAM_SCAN_DEPTH = 4
STEAM_SCAN_LIMIT = 5000


def steam_directory_reason(real: str) -> Optional[str]:
    """Why excluding `real` would take Steam saves out of the backup, or None (spec 5.7, one fixed rule).

    That is the case for a `steamapps` directory itself and for any directory above one or above a
    Steam installation (Steam's own directory, `~/.local/share`, the Flatpak data of Steam):
    `steamapps/compatdata` holds the Proton prefixes with the saves, and Steam's own directory holds
    `userdata` and `config`. A Steam installation is recognised by `steam.sh` (so it counts before the
    first game exists, when there is no `steamapps` yet) and a library by `steamapps` (a symlink counts).
    The directories below `steamapps` that are meant to be excluded (`common`, `shadercache`) do not
    trigger it. The search goes breadth-first, a few levels deep and over a bounded number of
    directories; a huge tree may exceed the bound, then there is no warning (best effort).
    """
    real = real.rstrip("/")
    if os.path.basename(real) == "steamapps":
        return "it is a steamapps directory, and compatdata (Proton prefixes with saves) lives in it"
    queue: Deque[Tuple[str, int]] = collections.deque([(real, 0)])
    scanned = 0
    while queue:
        current, depth = queue.popleft()
        scanned += 1
        if scanned > STEAM_SCAN_LIMIT:
            break
        try:
            with os.scandir(current) as it:
                entries = list(it)
        except OSError:
            continue
        for e in entries:
            if e.name == "steamapps":
                return "it contains a Steam library (%s)" % e.path
            if e.name == "steam.sh":
                return "it contains a Steam installation (%s)" % current
        if depth < STEAM_SCAN_DEPTH:
            queue.extend((e.path, depth + 1) for e in entries if e.is_dir(follow_symlinks=False))
    return None


def check_exclusions(ctx: Context) -> List[str]:
    """Problems with the recorded exclusions: a program that deletes and recreates its directory turns it back
    into a plain directory, which silently returns to the snapshots."""
    problems = []
    for e in ctx.cfg.excludes:
        if not os.path.isdir(e.path):
            problems.append("exclusion %s: the directory is missing; a restore will recreate it empty. To drop the "
                            f"exclusion: {NAME} exclude remove %s" % (e.path, e.path))
        elif not is_subvolume(ctx.runner, e.path):
            problems.append("exclusion %s is a plain directory again, so its content is back in the snapshots; "
                            f"run: {NAME} exclude add %s (or, to keep it in the backups: {NAME} exclude remove %s)"
                            % (e.path, e.path, e.path))
    return problems


def _already_a_subvolume(ctx: Context, real: str, nocow: bool) -> int:
    """The directory is a subvolume already: made by hand, or by a run that stopped after the exchange.
    Record it if it is not recorded, and point at the old directory if one was left behind."""
    assert ctx.cfg is not None
    leftover = real + NEW_SUFFIX
    if os.path.isdir(leftover) and not os.path.islink(leftover) and not is_subvolume(ctx.runner, leftover):
        warn("%s is probably the old directory of an exclusion that stopped after the exchange; it holds "
              "the original data and is still in the snapshots. Compare it with %s, then remove it yourself "
              "(rm -rf --one-file-system %s)." % (leftover, real, leftover))
    if any(e.path == real for e in ctx.cfg.excludes):
        print("%s is already an excluded subvolume; nothing to do" % real)
    elif ctx.runner.dry_run:
        print("%s is already a subvolume; it would be recorded in %s" % (real, ctx.config_path))
    else:
        record_exclude(ctx.config_path, real, nocow)
        print("%s is already a subvolume; recorded it in %s" % (real, ctx.config_path))
    return EXIT_OK


def cmd_exclude_add(ctx: Context, args: argparse.Namespace) -> int:
    plan = plan_exclude(ctx, args.path, args.nocow)
    if plan is None:
        return _already_a_subvolume(ctx, os.path.realpath(args.path), args.nocow)
    steam = steam_directory_reason(plan.path)
    if steam:
        warn("%s; excluding it would take saves and settings out of the backup. "
              "The directories meant for exclusion are steamapps/common and steamapps/shadercache." % steam)
        if not ctx.runner.dry_run and not confirm("Exclude %s anyway?" % plan.path, args.yes):
            raise Declined("not confirmed (use --yes to confirm without a terminal)")
    stamp = aside_stamp(ctx.now())
    print("exclude %s (inside subvolume %s)" % (plan.path, plan.subvolume))
    if plan.nocow and plan.copy_bytes:
        print("note: --nocow copies %s for real (no shared extents), this takes time and space" % human_size(plan.copy_bytes))
    if plan.external_links:
        warn("%d file(s) have a hard link outside this directory; hard links cannot cross subvolumes, so "
              "they become independent copies: %s" % (len(plan.external_links), ", ".join(plan.external_links[:5])))
    for cmd in exclude_steps(plan, args.keep_old, stamp).values():
        print("  " + shlex.join(cmd))
    if ctx.runner.dry_run:
        print("dry run: nothing was changed")
        return EXIT_OK
    execute_exclude(ctx, plan, args.keep_old)
    print("done: %s is now a subvolume and is no longer part of the snapshots." % plan.path)
    print(f"To undo: sudo {NAME} exclude remove %s" % shlex.quote(plan.path))
    print("Snapshots taken before this keep the old content: on this machine until the next send, on the backup "
          "disk until mirror.target_keep (%s) lets them go, in a savepoint until it is removed." % ctx.cfg.mirror.target_keep)
    return EXIT_OK


def cmd_exclude_list(ctx: Context, args: argparse.Namespace) -> int:
    res = ctx.runner.run(["btrfs", "subvolume", "list", ctx.cfg.pool])
    nested = [(parent, sv) for parent, sv in nested_subvolumes(parse_subvolume_list(res.stdout), ctx.cfg.subvolumes)]
    pool_paths = [os.path.join(ctx.cfg.pool, sv.path) for _, sv in nested]
    recorded, rows = [], []
    for e in ctx.cfg.excludes:
        state = "subvolume" if is_subvolume(ctx.runner, e.path) else "NOT a subvolume (directory missing or plain)"
        recorded.append(e.path)
        rows.append((e.path, state + (", no-CoW" if e.nocow else "")))
    for pp in pool_paths:
        if not any(os.path.exists(r) and os.path.samefile(r, pp) for r in recorded):
            rows.append((pp, "subvolume, not recorded in %s" % ctx.config_path))
    for text in columns(rows):
        print(text)
    if not ctx.cfg.excludes and not pool_paths:
        print("no exclusions")
    return EXIT_OK
