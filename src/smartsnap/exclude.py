"""Exclusions: a directory becomes a nested subvolume, which snapshots skip (spec 5.7, E.9)."""
from __future__ import annotations

import argparse
import collections
import dataclasses
import logging
import os
import shlex
import stat as statmod
from typing import Any, Deque, Dict, List, Optional, Tuple

from .config import append_exclude_to_config
from .context import Context
from .errors import EXIT_OK, Declined, Failure, SmartsnapError, VerificationError
from .parsers import (nested_subvolumes, parse_findmnt, parse_lsattr_nocow, parse_lsattr_recursive,
                      parse_subvolume_list, unescape_mountinfo)
from .preflight import check_mv_exchange
from .runner import tail
from .ui import confirm

log = logging.getLogger("smartsnap")

NEW_SUFFIX = ".smartsnap-new"


@dataclasses.dataclass
class ExcludePlan:
    path: str          # the directory, resolved
    subvolume: str     # the configured subvolume it lies in
    mountpoint: str    # where that subvolume is mounted
    new_path: str      # sibling that receives the new subvolume, and afterwards the old directory
    nocow: bool
    copy_bytes: int = 0  # data that is really copied (no-CoW only; a reflink copies nothing)
    external_links: List[str] = dataclasses.field(default_factory=list)  # files with a hard link outside


def is_subvolume(runner: Any, path: str) -> bool:
    """True for the root of any subvolume (`btrfs subvolume show` succeeds only there)."""
    return runner.run(["btrfs", "subvolume", "show", path], check=False).returncode == 0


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
    for rel, full in _walk_tree(path).items():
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
    mv = check_mv_exchange(ctx.runner)
    if not mv.ok:
        raise Failure("%s; the exchange of the two directories cannot be done" % mv.detail)
    res = ctx.runner.run(["findmnt", "-J", "-T", real])
    mounts = parse_findmnt(res.stdout)
    if not mounts:
        raise Failure("cannot find the mount of %s" % real)
    mount = mounts[0]
    subvol = (mount.options.get("subvol") or "").lstrip("/")
    if mount.fstype != "btrfs" or subvol not in ctx.cfg.subvolumes:
        raise Failure("%s is not inside one of the backed-up subvolumes (%s)" % (real, ", ".join(ctx.cfg.subvolumes)))
    if real == mount.target or os.path.ismount(real):
        raise Failure("%s is a mount point or the root of a subvolume" % real)
    if is_subvolume(ctx.runner, real):
        return None
    walk = os.path.dirname(real)
    while walk.startswith(mount.target.rstrip("/") + "/") and walk != mount.target:
        if is_subvolume(ctx.runner, walk):
            raise Failure("%s lies inside the nested subvolume %s, which is already outside the snapshots" % (real, walk))
        walk = os.path.dirname(walk)
    res = ctx.runner.run(["btrfs", "subvolume", "list", "-o", real], check=False)
    if res.returncode != 0:
        raise Failure("cannot look for nested subvolumes in %s: %s" % (real, tail(res.stderr, 1)))
    nested = parse_subvolume_list(res.stdout)
    if nested:
        raise Failure("%s contains nested subvolumes (%s); exclude them one by one" % (real, ", ".join(s.path for s in nested[:3])))
    mounted = mounts_under(real, mountinfo)
    if mounted:
        raise Failure("%s contains mount points (%s); the copy would take other file systems with it. "
                      "Unmount them or exclude a directory that has none" % (real, ", ".join(mounted[:3])))
    busy = open_files_under(real, proc)
    if busy:
        raise Failure("%s is in use; close the programs first:\n  %s" % (
            real, "\n  ".join("%d %s: %s" % b for b in busy[:5])))
    new_path = real + NEW_SUFFIX
    if os.path.lexists(new_path):
        if not os.path.islink(new_path) and is_subvolume(ctx.runner, new_path):
            raise Failure("%s exists and is a subvolume: the unfinished copy of an interrupted run. The original "
                          "is untouched; remove the copy with: btrfs subvolume delete %s" % (new_path, new_path))
        raise Failure("%s exists and is not a subvolume, so it is not a copy made by smartsnap; rename or remove "
                      "it, then run again. Nothing was changed." % new_path)
    copy_bytes = 0
    if nocow:
        # A no-CoW directory cannot share extents with CoW files (cloning into it fails with EINVAL,
        # measured 2026-11-15), so the data is copied for real and needs the space.
        du = ctx.runner.run(["du", "-sb", "--", real])
        try:
            copy_bytes = int(du.stdout.split()[0])
        except (IndexError, ValueError):
            raise Failure("cannot read the size of %s from du: %r" % (real, du.stdout[:60]))
        st = os.statvfs(real)
        free = st.f_bavail * st.f_frsize
        if copy_bytes * 1.1 > free:
            raise Failure("--nocow copies the data for real: %d MiB needed, %d MiB free" % (copy_bytes >> 20, free >> 20))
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


def _walk_tree(root: str) -> Dict[str, str]:
    out = {"": root}
    stack = [""]
    while stack:
        rel = stack.pop()
        with os.scandir(os.path.join(root, rel) if rel else root) as it:
            for e in it:
                r = os.path.join(rel, e.name) if rel else e.name
                out[r] = e.path
                if e.is_dir(follow_symlinks=False):
                    stack.append(r)
    return out


def _xattrs(path: str) -> Dict[str, bytes]:
    try:
        return {n: os.getxattr(path, n, follow_symlinks=False) for n in os.listxattr(path, follow_symlinks=False)}
    except OSError:
        return {}


def _describe(path: str, rel: str) -> Dict[str, Any]:
    st = os.lstat(path)
    kind = statmod.S_IFMT(st.st_mode)
    info: Dict[str, Any] = {"type": kind, "mode": statmod.S_IMODE(st.st_mode), "uid": st.st_uid, "gid": st.st_gid,
                            "xattrs": _xattrs(path)}
    if statmod.S_ISREG(kind):
        info["size"] = st.st_size
        info["mtime_ns"] = st.st_mtime_ns
    elif statmod.S_ISLNK(kind):
        info["target"] = os.readlink(path)  # a symlink's own time is not compared
    elif statmod.S_ISDIR(kind):
        if rel:  # the top directory's time is set by the creation of the subvolume, not by the copy
            info["mtime_ns"] = st.st_mtime_ns
    elif statmod.S_ISCHR(kind) or statmod.S_ISBLK(kind):
        info["rdev"] = st.st_rdev
    return info


def compare_trees(a: str, b: str, limit: int = 20) -> List[str]:
    """Differences between two directory trees: names, types, sizes, times, modes, owners, links, xattrs."""
    ta, tb = _walk_tree(a), _walk_tree(b)
    diffs = ["only in the original: %s" % r for r in sorted(set(ta) - set(tb))]
    diffs += ["only in the copy: %s" % r for r in sorted(set(tb) - set(ta))]
    for rel in sorted(set(ta) & set(tb)):
        da, db = _describe(ta[rel], rel), _describe(tb[rel], rel)
        for key in sorted(set(da) | set(db)):
            if da.get(key) != db.get(key):
                diffs.append("%s: %s differs" % (rel or ".", key))
    if len(diffs) > limit:
        diffs = diffs[:limit] + ["... and %d more" % (len(diffs) - limit)]
    return diffs


def execute_exclude(ctx: Context, plan: ExcludePlan, keep_old: bool, proc: str = "/proc") -> None:
    """Create, fill, verify, exchange. The original directory is removed only after every check passed.

    The copy of a large directory takes time, and a program may start using the directory meanwhile. Two
    checks close that window: the directory is checked for use again right before the exchange, and after
    the exchange the old directory is compared with the new subvolume once more before it is removed.
    """
    r = ctx.runner
    stamp = ctx.now().strftime("%Y%m%dT%H%M%S")
    steps = exclude_steps(plan, keep_old, stamp)
    for name in ("create", "nocow", "copy"):
        if name not in steps:
            continue
        r.run(steps[name], mutating=True)
        if name == "nocow" and not parse_lsattr_nocow(r.run(["lsattr", "-d", plan.new_path]).stdout):
            raise VerificationError("the no-CoW flag was not set on %s; nothing was copied" % plan.new_path)
    try:
        diffs = compare_trees(plan.path, plan.new_path)
    except OSError as exc:  # a file vanished or became unreadable during the walk
        raise VerificationError("the copy could not be compared with the original (%s); nothing was exchanged or "
                                "removed. The copy is the new subvolume %s; remove it with: btrfs subvolume delete %s"
                                % (exc, plan.new_path, plan.new_path))
    if plan.nocow and not diffs:
        lacking = files_without_nocow(r, plan.new_path)
        if lacking:
            diffs = ["not no-CoW: %s" % rel for rel in lacking[:10]]
    if diffs:
        raise VerificationError(
            "the copy differs from the original, nothing was exchanged or removed.\n"
            "  original: %s\n  copy (a new subvolume): %s\n  differences:\n    %s"
            % (plan.path, plan.new_path, "\n    ".join(diffs)))
    busy = open_files_under(plan.path, proc)
    if busy:
        raise Failure("%s became busy during the copy, so nothing was exchanged or removed:\n  %s\n"
                      "The copy is the new subvolume %s; remove it with: btrfs subvolume delete %s"
                      % (plan.path, "\n  ".join("%d %s: %s" % b for b in busy[:5]), plan.new_path, plan.new_path))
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
        if append_exclude_to_config(ctx.config_path, plan.path, plan.nocow):
            log.info("recorded in %s", ctx.config_path)
    except (SmartsnapError, OSError) as exc:
        raise Failure("%s\n%s is now an excluded subvolume, but the exclusion is not recorded in %s. "
                      "The old directory, with the original data, is at %s. Fix the cause, then run "
                      "`smartsnap exclude add %s` again to record it, and remove the old directory yourself "
                      "(rm -rf --one-file-system %s) once you are sure the new one is complete."
                      % (exc, plan.path, ctx.config_path, old, plan.path, old))
    if os.path.islink(old) or not os.path.isdir(old):
        raise VerificationError("%s is not the old directory; not removing anything" % old)
    if not keep_old:  # nothing is removed with --keep-old, so there is nothing to protect
        try:
            changed = compare_trees(old, plan.path)
        except OSError as exc:
            changed = ["the comparison itself failed: %s" % exc]
        if changed:
            raise VerificationError(
                "the old directory differs from the new subvolume, so it was not removed: something changed "
                "between the copy and the exchange. The exclusion is in effect and recorded; the old directory, "
                "with the original data, is at %s. Copy what is missing into %s, then remove it yourself "
                "(rm -rf --one-file-system %s).\n  differences:\n    %s"
                % (old, plan.path, old, "\n    ".join(changed)))
    r.run(steps["finish"], mutating=True)  # remove it, or rename it with --keep-old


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
            problems.append("exclusion %s: the directory is missing; a restore will recreate it empty" % e.path)
        elif not is_subvolume(ctx.runner, e.path):
            problems.append("exclusion %s is a plain directory again, so its content is back in the snapshots; "
                            "run: smartsnap exclude add %s" % (e.path, e.path))
    return problems


def _already_a_subvolume(ctx: Context, real: str, nocow: bool) -> int:
    """The directory is a subvolume already: made by hand, or by a run that stopped after the exchange.
    Record it if it is not recorded, and point at the old directory if one was left behind."""
    assert ctx.cfg is not None
    leftover = real + NEW_SUFFIX
    if os.path.isdir(leftover) and not os.path.islink(leftover) and not is_subvolume(ctx.runner, leftover):
        print("warning: %s is probably the old directory of an exclusion that stopped after the exchange; it holds "
              "the original data and is still in the snapshots. Compare it with %s, then remove it yourself "
              "(rm -rf --one-file-system %s)." % (leftover, real, leftover))
    if any(e.path == real for e in ctx.cfg.excludes):
        print("%s is already an excluded subvolume; nothing to do" % real)
    elif ctx.runner.dry_run:
        print("%s is already a subvolume; it would be recorded in %s" % (real, ctx.config_path))
    else:
        append_exclude_to_config(ctx.config_path, real, nocow)
        print("%s is already a subvolume; recorded it in %s" % (real, ctx.config_path))
    return EXIT_OK


def cmd_exclude_add(ctx: Context, args: argparse.Namespace) -> int:
    plan = plan_exclude(ctx, args.path, args.nocow)
    if plan is None:
        return _already_a_subvolume(ctx, os.path.realpath(args.path), args.nocow)
    steam = steam_directory_reason(plan.path)
    if steam:
        print("warning: %s; excluding it would take saves and settings out of the backup. "
              "The directories meant for exclusion are steamapps/common and steamapps/shadercache." % steam)
        if not ctx.runner.dry_run and not confirm("Exclude %s anyway?" % plan.path, args.yes):
            raise Declined("not confirmed (use --yes to confirm without a terminal)")
    stamp = ctx.now().strftime("%Y%m%dT%H%M%S")
    print("exclude %s (inside subvolume %s)" % (plan.path, plan.subvolume))
    if plan.nocow and plan.copy_bytes:
        print("note: --nocow copies %d MiB for real (no shared extents), this takes time and space" % (plan.copy_bytes >> 20))
    if plan.external_links:
        print("warning: %d file(s) have a hard link outside this directory; hard links cannot cross subvolumes, so "
              "they become independent copies: %s" % (len(plan.external_links), ", ".join(plan.external_links[:5])))
    for cmd in exclude_steps(plan, args.keep_old, stamp).values():
        print("  " + shlex.join(cmd))
    if ctx.runner.dry_run:
        print("dry run: nothing was changed")
        return EXIT_OK
    execute_exclude(ctx, plan, args.keep_old)
    print("done: %s is now a subvolume and is no longer part of the snapshots." % plan.path)
    print("Snapshots taken before this keep the old content until they expire "
          "(local retention %s); the space comes back then." % ctx.cfg.retention.local)
    return EXIT_OK


def cmd_exclude_list(ctx: Context, args: argparse.Namespace) -> int:
    res = ctx.runner.run(["btrfs", "subvolume", "list", ctx.cfg.pool])
    nested = [(parent, sv) for parent, sv in nested_subvolumes(parse_subvolume_list(res.stdout), ctx.cfg.subvolumes)]
    pool_paths = [os.path.join(ctx.cfg.pool, sv.path) for _, sv in nested]
    recorded = []
    for e in ctx.cfg.excludes:
        state = "subvolume" if is_subvolume(ctx.runner, e.path) else "NOT a subvolume (directory missing or plain)"
        recorded.append(e.path)
        print("%-60s %s%s" % (e.path, state, ", no-CoW" if e.nocow else ""))
    for pp in pool_paths:
        if not any(os.path.exists(r) and os.path.samefile(r, pp) for r in recorded):
            print("%-60s subvolume, not recorded in %s" % (pp, ctx.config_path))
    if not ctx.cfg.excludes and not pool_paths:
        print("no exclusions")
    return EXIT_OK
