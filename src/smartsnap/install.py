"""`install` (spec 5.2, E.11): put the tool, its configuration and its units on the system.

The command computes a plan first, without changing anything (that is what `--dry-run` prints), and
only then applies it. Every step is idempotent: a file that already has the intended content is left
alone, so a run that stopped half-way is repeated by running the command again.
"""
from __future__ import annotations

import dataclasses
import json
import logging
import os
import sys
import zipfile
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import BUILD_FILE, NAME, build_label
from . import store
from .activity import activity
from .config import Config, config_to_dict
from .context import Context, pool_fstab, resolve_user, system_device, unit_active, unit_enabled, unit_state
from .errors import EXIT_OK, Declined, Failure, PreconditionError, VerificationError
from .files import atomic_write, built_file
from .fstree import walk_device
from .parsers import parse_findmnt, parse_fstab, parse_passwd
from .preflight import check_btrbk, untested_image_warning
from .render import (BTRBK_BIN, CHECK_TIMER, INSTALL_BIN, OBSOLETE_FILES, OBSOLETE_TIMER, OLD_UNIT_DIR, SEND_TIMER,
                     UDEV_RULE_PATH, UNIT_DIR, moved_units, pool_fstab_line, render_all)
from .runner import tail
from . import differences
from .capture import collect_subvolumes
from .text import columns, human_size, warn
from .ui import choose, terminal_line

log = logging.getLogger(NAME)

OLD_TIMER = "btrbk.timer"           # the schedule of the first instruction; the program replaces it
LARGE_FILE_BYTES = 1 << 30
LARGE_FILES_SHOWN = 10
TIMERS = (SEND_TIMER, CHECK_TIMER)
# The timers whose command exists. A timer that runs a command which is not there yet only fails and
# notifies, which is worse than no timer. Both exist now; a new timer joins the list with its command (spec E.11).
READY_TIMERS = (SEND_TIMER, CHECK_TIMER)


@dataclasses.dataclass
class FileAction:
    path: str       # as the system sees it (the host root of the context is applied when writing)
    kind: str       # "new", "changed" or "unchanged"
    data: bytes
    mode: int


@dataclasses.dataclass
class InstallPlan:
    binaries: List[FileAction]
    config_path: str
    config_kind: str                      # "new", "changed" or "unchanged"
    config_text: Optional[str]            # the new text of config.json, None when it is already so
    config_added: List[str]
    files: List[FileAction]               # generated btrbk configs, units, udev rule
    old_timer: Optional[str]              # state of the old btrbk.timer when it is enabled
    obsolete: List[str]                   # files of the archive model (before D9) that are still there
    obsolete_timer: bool                  # its hourly timer is still enabled
    moved: List[str]                      # units in the old directory (E.8, E.11), removed; their timers re-enabled
    timers_enabled: List[str]             # the timers of READY_TIMERS that are enabled already
    large_files: List[Tuple[str, int]]    # (path, allocated bytes), largest first
    not_restored: List[Dict[str, Any]]    # the rows of the list of differences, measured now (E.23)
    snapshot_dir: Optional[str]           # the snapshot directory on the pool when it does not exist yet
    warnings: List[str]
    notes: List[str]


def _read(path: str) -> bytes:
    with open(path, "rb") as fh:
        return fh.read()


def _action(ctx: Context, path: str, data: bytes, mode: int) -> FileAction:
    real = ctx.host.path(path)
    try:
        old = _read(real)
        old_mode = os.stat(real).st_mode & 0o7777
    except FileNotFoundError:
        return FileAction(path, "new", data, mode)
    return FileAction(path, "unchanged" if old == data and old_mode == mode else "changed", data, mode)


def old_timer_state(ctx: Context) -> Optional[str]:
    """Describes the old btrbk.timer if it is enabled, else None."""
    state = unit_enabled(ctx, OLD_TIMER)
    if not state:  # not enabled, or no systemctl
        return None
    active = unit_state(ctx, OLD_TIMER) or "unknown"
    return "%s, %s" % (state, active)


def pool_fstab_problem(ctx: Context) -> Optional[str]:
    """The pool's fstab line (E.5): missing, or not `UUID=` of the system's file system (reported, never fixed: the
    usual mistake is the UUID of the LUKS container instead of the btrfs one, and `nofail` hides it)."""
    cfg = ctx.cfg
    try:
        uuid: Optional[str] = system_device(ctx.runner)[1]
    except Failure:
        uuid = None
    has_line, wrong = pool_fstab(ctx, uuid or "")
    if not has_line:
        return ("%s is not in /etc/fstab, so the pool is not mounted after a reboot; add: %s"
                % (cfg.pool, pool_fstab_line(uuid or "<btrfs UUID>", cfg.pool)))
    if wrong and uuid:
        return ("the fstab line for %s mounts %s, but the system's file system has UUID %s (the UUID of the LUKS "
                "container instead of the btrfs one is the usual mistake); the mount fails at boot and `nofail` hides "
                "it" % (cfg.pool, wrong, uuid))
    return None


def compression_problem(ctx: Context) -> Optional[str]:
    res = ctx.runner.run(["findmnt", "-J", "-M", ctx.cfg.pool], check=False)
    if res.returncode != 0:
        return None
    mounts = parse_findmnt(res.stdout)
    if mounts and not any(k.startswith("compress") for k in mounts[0].options):
        return ("compression is not in effect (no compress option on the mount of %s); a known fault of Atomic "
                "Desktops with mount options from fstab, see spec Q9" % ctx.cfg.pool)
    return None


def snapper_problem(ctx: Context) -> Optional[str]:
    try:
        res = ctx.runner.run(["snapper", "list-configs"], check=False)
    except Failure:
        return None  # snapper is not installed
    if res.returncode != 0:
        return None
    for line in res.stdout.splitlines():
        cells = [c.strip() for c in line.split("|")]
        if cells[-1] in ("/home", "/var/home"):
            how = ("ujust configure-snapshots" if ctx.host.exists("/usr/bin/ujust")
                   else "sudo snapper -c %s delete-config" % cells[0])  # the image's own way, when it has one
            return ("snapper has a configuration for the home directory; two tools must not manage snapshots of the "
                    "same subvolume (disable it: %s)" % how)
    return None


def find_large_files(ctx: Context) -> List[Tuple[str, int]]:
    """Files of 1 GiB or more in the backed-up subvolumes, by allocated size. They enter every snapshot;
    that is the moment to decide about `exclude add`. Nested subvolumes are skipped (they are outside the
    snapshots) and sparse files count by what they occupy."""
    cfg = ctx.cfg
    fstab = parse_fstab(ctx.host.read_text("/etc/fstab") or "")
    found: List[Tuple[str, int]] = []
    with activity("looking for files of 1 GiB or more", "entries") as act:
        for sv in cfg.subvolumes:
            _large_files(ctx, cfg.pool, sv, fstab, found, act.add)
    return sorted(found, key=lambda f: -f[1])


def _large_files(ctx: Context, pool: str, sv: str, fstab: List[Any], found: List[Tuple[str, int]],
                 seen: Callable[[int], None]) -> None:
    """The large files of one subvolume into `found`; `seen(n)` after each directory (ADR-0115)."""
    root = ctx.host.path(os.path.join(pool, sv))
    mount = next((e.mountpoint for e in fstab if e.fstype == "btrfs" and e.options.get("subvol") == sv), None)
    shown_root = mount or os.path.join(pool, sv)
    for e, st in walk_device(root, seen):
        if e.is_file(follow_symlinks=False) and st.st_blocks * 512 >= LARGE_FILE_BYTES:
            found.append((os.path.join(shown_root, os.path.relpath(e.path, root)), st.st_blocks * 512))


@dataclasses.dataclass
class Choices:
    """The answers of the template of section 8 (5.2 steps 5 and 6): the defaults are what `install` is run for,
    the flags preset them, the person may switch them before anything is written."""
    disable_old: bool = True   # disable the old btrbk.timer; offered only when it is enabled
    enable: bool = False       # enable the ready timers; offered only when one of them is not enabled yet


OLD_ITEM, TIMERS_ITEM = "old", "timers"


def choice_items(plan: InstallPlan) -> List[str]:
    """The numbered items of the template, in order; none when there is nothing to choose."""
    items = [OLD_ITEM] if plan.old_timer else []
    return items + ([TIMERS_ITEM] if timers_to_enable(plan) else [])


def timers_to_enable(plan: InstallPlan) -> List[str]:
    return [t for t in READY_TIMERS if t not in plan.timers_enabled]


def switch(choices: Choices, item: str) -> None:
    if item == OLD_ITEM:
        choices.disable_old = not choices.disable_old
    else:
        choices.enable = not choices.enable


def choice_lines(plan: InstallPlan, choices: Choices) -> List[str]:
    """The table of the template: one numbered line per item with its answer, and how to preset it."""
    out = ["choices:"]
    for n, item in enumerate(choice_items(plan), 1):
        if item == OLD_ITEM:
            out.append(f"  %d %-4s disable %s (%s; it would run next to {NAME}'s; its files and "
                       "/etc/btrbk/btrbk.conf stay)" % (n, "yes" if choices.disable_old else "no", OLD_TIMER,
                                                         plan.old_timer))
        else:
            out.append("  %d %-4s enable %s" % (n, "yes" if choices.enable else "no", ", ".join(timers_to_enable(plan))))
            if plan.large_files:
                out.append(f"         %d file(s) of 1 GiB or more enter every snapshot (above); `sudo {NAME} exclude add` "
                           "keeps them out" % len(plan.large_files))
    out.append("  switch an item by its number at the question, or with --enable-timers and --keep-btrbk-timer")
    return out


def _not_restored(ctx: Context, warnings: List[str]) -> List[Dict[str, Any]]:
    """The list of differences as the next `send` will write it (E.23), shown next to the large files: what the
    backups will not hold is decided here, with `exclude add` (10.5 step 4)."""
    subvolumes = collect_subvolumes(ctx, warnings)
    return differences.rows(ctx.cfg, subvolumes, differences.measure(ctx, subvolumes))


def _label_of(path: str) -> str:
    """The build a built file says it is (ADR-0143)."""
    try:
        with zipfile.ZipFile(path) as z:
            return build_label(z.read("%s/%s" % (__package__, BUILD_FILE)))
    except (OSError, KeyError, zipfile.BadZipFile):
        return build_label(None)


def _which_build(ctx: Context, src: str, kind: str) -> str:
    """The line of the plan that says which program is put in place of which (ADR-0143)."""
    installed, new = ctx.host.path(INSTALL_BIN), _label_of(src)
    if os.path.realpath(src) == os.path.realpath(installed):
        return ("program: this is the installed file itself (%s), so nothing newer comes from it; to install another "
                f"build, run that file by its path, such as sudo build/{NAME} install" % new)
    if kind == "unchanged":
        return "program: %s, the same file as the installed one" % new
    if not os.path.exists(installed):
        return "program: %s, not installed yet" % new
    return "program: the installed %s is replaced by %s" % (_label_of(installed), new)


def plan_install(ctx: Context, argv0: str) -> InstallPlan:
    cfg = ctx.cfg
    warnings: List[str] = []
    notes: List[str] = []
    binaries: List[FileAction] = []

    src = built_file(argv0)
    if src is None:
        msg = (f"{NAME} is not running from the built single file, so there is nothing to copy to %s. "
               f"Build it and run that: python3 tools/build.py && sudo build/{NAME} install" % INSTALL_BIN)
        if not ctx.runner.dry_run:
            raise PreconditionError(msg)
        warnings.append(msg)
    else:
        binaries.append(_action(ctx, INSTALL_BIN, _read(src), 0o755))
        notes.append(_which_build(ctx, src, binaries[-1].kind))
    next_to = os.path.join(os.path.dirname(src), "btrbk") if src else None
    if next_to and os.path.isfile(next_to):
        binaries.append(_action(ctx, BTRBK_BIN, _read(next_to), 0o755))
    else:
        found = check_btrbk(ctx)
        if not found.ok:
            raise PreconditionError(
                f"btrbk is needed (%s) and there is none next to the {NAME} file to copy. Put the btrbk script "
                "next to it (it is there on the backup disk) or install btrbk first" % found.detail)
        notes.append("btrbk: %s, kept as it is" % found.detail)

    passwd = parse_passwd(ctx.host.read_text("/etc/passwd") or "")
    user = resolve_user(ctx, passwd).name
    config_text, added, config_kind = plan_config(ctx, dataclasses.replace(cfg, user=cfg.user or user))

    files = [_action(ctx, path, text.encode("utf-8"), 0o644) for path, text in sorted(render_all(cfg).items())]

    for problem in (untested_image_warning(ctx), pool_fstab_problem(ctx), compression_problem(ctx),
                    snapper_problem(ctx), old_config_problem(ctx)):
        if problem:
            warnings.append(problem)
    obsolete = [p for p in OBSOLETE_FILES if ctx.host.exists(p)]
    obsolete_timer = bool(unit_enabled(ctx, OBSOLETE_TIMER))
    moved = [p for p in moved_units(cfg) if ctx.host.exists(p)]
    timers_enabled = [t for t in READY_TIMERS if unit_enabled(ctx, t)]
    # btrbk refuses to run without the snapshot directory (found on the first send of a fresh VM, E.20)
    snapdir = os.path.join(cfg.pool, cfg.snapshot_dir)
    return InstallPlan(binaries, ctx.config_path, config_kind, config_text, added, files, old_timer_state(ctx),
                       obsolete, obsolete_timer, moved, timers_enabled, find_large_files(ctx), _not_restored(ctx, warnings),
                       None if os.path.isdir(ctx.host.path(snapdir)) else snapdir, warnings, notes)


def plan_config(ctx: Context, cfg: Config) -> Tuple[Optional[str], List[str], str]:
    """(the new text of config.json or None when it is already so, the keys the file lacked, new/changed/unchanged).
    The file is written from the model (ADR-0083): every key with its value or its default; the caller sets only the
    user, and only when the file names none."""
    old = ctx.host.read_text(ctx.config_path)
    new = store.dumps(config_to_dict(cfg)).decode("utf-8")
    if old == new:
        return None, [], "unchanged"
    old_keys = set(json.loads(old)) if old is not None else set()
    return new, sorted(set(json.loads(new)) - old_keys - {"format"}), "new" if old is None else "changed"


OLD_CONFIG = f"/etc/{NAME}/config.toml"  # before ADR-0083; never read


def old_config_problem(ctx: Context) -> Optional[str]:
    """A config.toml of an earlier version is not read (ADR-0083): its disks and exclusions are not in config.json
    until a command records them."""
    if not ctx.host.exists(OLD_CONFIG):
        return None
    return (f"%s is of an earlier version and is not read: record its disks with `sudo {NAME} disk adopt DEVICE` "
            f"and its exclusions with `sudo {NAME} exclude add PATH`, then remove it" % OLD_CONFIG)


def _replaced_lines(plan: InstallPlan) -> List[str]:
    """What an earlier install left that is removed or moved."""
    out: List[str] = []
    if plan.obsolete or plan.obsolete_timer:
        out.append("from before the mirror model (spec D9), removed:")
        if plan.obsolete_timer:
            out.append("  %s is enabled; it is disabled (snapshots are taken by send now)" % OBSOLETE_TIMER)
        for p in plan.obsolete:
            out.append("  %s" % p)
    if plan.moved:
        out.append("units of an earlier install, moved to %s (spec E.8), removed here:" % UNIT_DIR)
        out += ["  %s" % p for p in plan.moved]
    return out


def _large_file_lines(plan: InstallPlan) -> List[str]:
    if not plan.large_files:
        return []
    out = [""]  # the advice on what to exclude stands apart from the plan, and from the next list
    out.append("files of 1 GiB or more in the backed-up subvolumes (they enter every snapshot; consider "
               f"`sudo {NAME} exclude add` on the directory that holds them):")
    out += columns([(human_size(size), path) for path, size in plan.large_files[:LARGE_FILES_SHOWN]], "  ", right=(0,))
    if len(plan.large_files) > LARGE_FILES_SHOWN:
        out.append("  ... and %d more" % (len(plan.large_files) - LARGE_FILES_SHOWN))
    return out


def _not_restored_lines(plan: InstallPlan) -> List[str]:
    shown = [r for r in plan.not_restored if r["what"] in (differences.SUBVOLUME, differences.VAR)]
    if not shown:
        return []
    out = [""]  # found 2026-12-08: read as the heading of the large files above it
    out.append(f"not in the backups, so a restore does not bring them back (`sudo {NAME} differences` after the "
               "first send says why):")
    out += ["  " + text for text in differences.lines(shown)]
    rest = len(plan.not_restored) - len(shown)
    if rest:
        out.append("  and %d rule(s) of /etc and of the kernel arguments" % rest)
    return out


def format_plan(plan: InstallPlan) -> str:
    out: List[str] = []
    out.append("programs:")
    out += columns([(a.path, a.kind, human_size(len(a.data))) for a in plan.binaries], "  ", right=(2,))
    for n in plan.notes:
        out.append("  " + n)
    out.append("configuration %s:" % plan.config_path)
    if plan.config_text is None:
        out.append("  nothing is missing")
    else:
        out.append("  %s; keys to add: %s" % ("file is created" if plan.config_kind == "new" else
                                              "written again from its values, which stay",
                                              ", ".join(plan.config_added) or "none"))
    out.append("generated files:")
    out += columns([(a.path, a.kind) for a in plan.files], "  ")
    if plan.snapshot_dir:
        out += ["snapshot directory:"] + columns([(plan.snapshot_dir, "new")], "  ")
    out += _replaced_lines(plan) + _large_file_lines(plan) + _not_restored_lines(plan)
    for w in plan.warnings:
        out.append("warning: " + w)
    pending = [t for t in TIMERS if t not in READY_TIMERS]
    out.append("timers: %s" % timers_line(plan.timers_enabled))
    if pending:
        out.append("  not yet enabled by --enable-timers, because the command they run is not implemented: %s"
                   % ", ".join(pending))
    return "\n".join(out)


def timers_line(enabled: List[str]) -> str:
    """What the timers are now, from their state: a second `install` without --enable-timers leaves enabled timers
    enabled, and the line must not call them off (host, 2026-11-21). Whether the others get enabled is an item of
    the choices."""
    rest = [t for t in READY_TIMERS if t not in enabled]
    parts = ["enabled: %s" % ", ".join(enabled)] if enabled else []
    if rest:
        parts.append("written, not enabled: %s" % ", ".join(rest))
    return "; ".join(parts)


def _write(ctx: Context, action: FileAction) -> None:
    real = ctx.host.path(action.path)
    os.makedirs(os.path.dirname(real), exist_ok=True)
    atomic_write(real, action.data, action.mode)
    if _read(real) != action.data or os.stat(real).st_mode & 0o7777 != action.mode:
        raise VerificationError("%s was written but does not read back as intended" % action.path)
    print("  wrote %s" % action.path)


def _write_files(ctx: Context, plan: InstallPlan) -> List[FileAction]:
    """The programs, the configuration and the generated files; returns the generated files that changed."""
    for a in plan.binaries:
        if a.kind != "unchanged":
            _write(ctx, a)
    if plan.config_text is not None:
        real = ctx.host.path(plan.config_path)
        os.makedirs(os.path.dirname(real), exist_ok=True)
        atomic_write(real, plan.config_text.encode("utf-8"), 0o644)
        print("  wrote %s (added: %s)" % (plan.config_path, ", ".join(plan.config_added) or "none"))
    changed = [a for a in plan.files if a.kind != "unchanged"]
    for a in changed:
        _write(ctx, a)
    if plan.snapshot_dir:
        os.makedirs(ctx.host.path(plan.snapshot_dir), mode=0o755, exist_ok=True)
        print("  created %s" % plan.snapshot_dir)
    return changed


def _remove_replaced(ctx: Context, plan: InstallPlan, changed: List[FileAction]) -> None:
    """What the new files replace goes, and systemd and udev read what is there now."""
    r = ctx.runner
    if plan.obsolete_timer:
        r.run(["systemctl", "disable", "--now", OBSOLETE_TIMER], mutating=True)
        print("  disabled %s" % OBSOLETE_TIMER)
    for p in plan.obsolete:  # generated by the program and never edited by hand (4.1), so nothing of the person's is lost
        os.remove(ctx.host.path(p))
        print("  removed %s" % p)
    for p in plan.moved:  # generated too; the new copy in UNIT_DIR was written above
        os.remove(ctx.host.path(p))
        print("  removed %s (moved to %s)" % (p, UNIT_DIR))
    if plan.obsolete or plan.moved or any(a.path.startswith(UNIT_DIR) or a.path == UDEV_RULE_PATH for a in changed):
        r.run(["systemctl", "daemon-reload"], mutating=True)
        r.run(["udevadm", "control", "--reload"], mutating=True)
    moved_timers = [t for t in plan.timers_enabled if os.path.join(OLD_UNIT_DIR, t) in plan.moved]
    if moved_timers:  # their links in timers.target.wants still point to the removed files
        r.run(["systemctl", "reenable"] + moved_timers, mutating=True)
        print("  re-enabled %s from %s" % (", ".join(moved_timers), UNIT_DIR))


def _set_timers(ctx: Context, plan: InstallPlan, choices: Choices) -> None:
    r = ctx.runner
    disabled_old = False
    if plan.old_timer:
        if choices.disable_old:
            r.run(["systemctl", "disable", "--now", OLD_TIMER], mutating=True)
            disabled_old = True
            print("  disabled %s (its files and /etc/btrbk/btrbk.conf are untouched)" % OLD_TIMER)
        else:
            warn(f"%s stays enabled; do not enable the {NAME} timers while it runs" % OLD_TIMER)

    rest = timers_to_enable(plan)
    if rest and choices.enable:
        r.run(["systemctl", "enable", "--now"] + rest, mutating=True)
        print("  enabled %s" % ", ".join(rest))
    if disabled_old and rest and not choices.enable:
        # Not "done" without saying it: from here on nothing takes snapshots by itself.
        warn(f"the old schedule is off and no {NAME} timer is enabled, so only plugging in the backup disk "
              f"backs up now. Enable the timers with `sudo {NAME} install --enable-timers`, or run `sudo {NAME} send` "
              "yourself.")


def _verify_running(ctx: Context) -> None:
    r = ctx.runner
    # What was installed has to run: an enabled timer that does not run is started, then looked at (ADR-0109).
    for t in [t for t in TIMERS if unit_enabled(ctx, t)]:
        if unit_active(ctx, t) is False:
            r.run(["systemctl", "start", t], mutating=True)
            if not r.dry_run and unit_active(ctx, t) is False:
                raise VerificationError("%s is enabled but does not run: see `systemctl status %s`" % (t, t))
    for cmd in ([INSTALL_BIN, "--version"], ["btrbk", "--version"]):
        res = r.run(cmd, check=False)
        if res.returncode != 0:
            raise VerificationError("the installed program does not run: %s\n%s" % (" ".join(cmd), tail(res.stderr)))


def apply_install(ctx: Context, plan: InstallPlan, choices: Choices) -> None:
    _remove_replaced(ctx, plan, _write_files(ctx, plan))
    _set_timers(ctx, plan, choices)
    _verify_running(ctx)


def cmd_install(ctx: Context, args, line=terminal_line) -> int:
    plan = plan_install(ctx, sys.argv[0])
    print(format_plan(plan))
    choices = Choices(disable_old=not args.keep_btrbk_timer, enable=args.enable_timers)
    items = choice_items(plan)
    show = lambda: choice_lines(plan, choices)  # noqa: E731
    if ctx.runner.dry_run or (items and args.yes):
        for text in show() if items else []:
            print(text)
    if ctx.runner.dry_run:
        print("dry run: nothing was changed")
        return EXIT_OK
    if items and not args.yes and not choose(line, len(items), show, lambda n: switch(choices, items[n - 1])):
        raise Declined("nothing was installed; the answers can also be given with --yes, --enable-timers and "
                       "--keep-btrbk-timer")
    print("installing:")
    apply_install(ctx, plan, choices)
    print("done. Run it again at any time: what is already as intended is left alone.")
    return EXIT_OK
