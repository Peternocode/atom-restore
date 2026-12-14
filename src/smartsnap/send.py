"""`send` (spec 5.5, D9, E.16, E.22): mirror the current state to every enrolled backup disk that is connected.

Started by udev when an enrolled disk appears and by its timer (`mirror.send_every`, E.8), or by hand. For each connected enrolled
disk, in one process and with the cleanup in `finally`: open it with its key file, mount it read-only, check that
it is the disk that was enrolled, only then make it writable; remove the savepoints the user removed since the last
send; let btrbk remove incomplete backups; capture, take the mirror snapshot and send it (btrbk prunes both sides);
send the savepoints the disk lacks; refresh the copy of the tool on the disk; record the result, unmount, close,
tell the person it is safe to unplug.
"""
from __future__ import annotations

import argparse
import dataclasses
import logging
import os
from typing import Any, Dict, List, Optional, Tuple

from . import NAME
from . import history, transfer
from . import home_manifest as manifest, store
from .blockdev import luks_devices, open_mappings
from .bundle import DIFFERENCES
from .config import Target
from .context import Context, fs_usage, timer_problem
from .differences import lines, read_last
from .errors import EXIT_OK, Failure, PreconditionError, ProgramError
from .files import atomic_write
from .notify import notify_user
from .parsers import SAVEPOINT_SUFFIX, parse_btrbk_summary, parse_snapshot_name
from .render import (BTRBK_BIN, BTRBK_CONF, HANDS_OFF, HANDS_ON, INSTALL_BIN, MIRROR_GROUP, SAVEPOINT_GROUP, TARGET_MOUNT,
                     render_all, target_dir, SEND_TIMER)
from .snapshot import btrbk, capture_now, record_local, require_btrbk_conf
from .snapshots import SAVEPOINTS_ON_DISK, SAVEPOINTS_PATH
from .state import STATE_PATH, load_state, update_state
from .target import (mounted_uuid, MARKER, MOUNT_OPTIONS, README_NAME, TOOL_DIR, check_marker, close_mapping, directories, key_path,
                     luks_opened, mounted, readme_text, unmount)
from .text import human_size, stored_time, warn

log = logging.getLogger(NAME)

MAPPING = f"{NAME}-target"  # /dev/mapper/<this>: the opened backup disk (`disk enroll` uses its own name)
GENERATED_DIR = "generated"   # under the tool's directory on the disk: the btrbk configs, the units, the udev rule


@dataclasses.dataclass
class Sent:
    full: int = 0
    incremental: int = 0
    deleted: int = 0
    usage: Dict[str, int] = dataclasses.field(default_factory=dict)  # used_bytes, free_bytes after the transfer
    warnings: List[str] = dataclasses.field(default_factory=list)
    savepoints: List[str] = dataclasses.field(default_factory=list)  # the savepoints on the disk afterwards
    removed: List[str] = dataclasses.field(default_factory=list)     # savepoints removed from it in this run
    bundle: str = ""                                                  # "written" or "unchanged"
    capture_warnings: int = 0
    image: Optional[str] = None                                       # the booted image, from the capture

    @property
    def total(self) -> int:
        return self.full + self.incremental


def _release(ctx: Context, mounted: bool, opened: bool) -> None:
    """Unmount and close what an earlier run left mounted and opened (`target.unmount`, `target.close_mapping`)."""
    if mounted:
        unmount(ctx, TARGET_MOUNT)
    if opened:
        close_mapping(ctx, MAPPING)


def release_stale(ctx: Context) -> None:
    """Leftovers of a run that was killed or whose disk was pulled out: a mount at the target path, an open mapping.
    The next run cleans them up (T-plug) instead of failing on them for ever."""
    mapper = "/dev/mapper/" + MAPPING
    mounted = ctx.runner.run(["findmnt", "-n", "-M", TARGET_MOUNT], check=False).returncode == 0
    opened = ctx.host.exists(mapper)
    if not (mounted or opened):
        return
    log.warning("an earlier send left %s behind; releasing it", " and ".join(
        x for x in (TARGET_MOUNT + " mounted" if mounted else "", mapper + " open" if opened else "") if x))
    _release(ctx, mounted, opened)
    if ctx.host.exists(mapper):
        raise Failure("%s is still open after an earlier send and could not be released; close it by hand: "
                      "umount -l %s; cryptsetup close %s" % (mapper, TARGET_MOUNT, MAPPING))


def _put(path: str, data: bytes, mode: int) -> None:
    """Write `path` unless it already holds these bytes with this mode."""
    try:
        with open(path, "rb") as fh:
            if fh.read() == data and (os.stat(path).st_mode & 0o7777) == mode:
                return
    except FileNotFoundError:
        pass
    os.makedirs(os.path.dirname(path), exist_ok=True)
    atomic_write(path, data, mode)


def refresh_tool(ctx: Context, mount_dir: str, target: Target, image: Optional[str]) -> List[str]:
    """Copy the tool, btrbk, the configuration and the generated files to the tool's directory on the disk, so that a new
    system can be restored from the disk alone (spec 4.2), and write README.txt anew (E.22). Returns what could not
    be copied, as warnings."""
    dest = os.path.join(mount_dir, TOOL_DIR)
    found = read_last(ctx)  # the list of the capture this send took (E.23); no secret in it, so readable by all
    readme = readme_text(ctx.cfg, target.luks_uuid, target.name, newest_mirror(ctx, "home"), image,
                         lines(found, reasons=True) if found is not None else None)
    _put(os.path.join(mount_dir, README_NAME), readme.encode("utf-8"), 0o644)
    if found is not None:
        _put(os.path.join(dest, DIFFERENCES), store.dumps({"rules": found}),
             0o644)
    warnings: List[str] = []
    for src, name, mode in ((INSTALL_BIN, NAME, 0o755), (BTRBK_BIN, "btrbk", 0o755), (ctx.config_path, "config.json", 0o644)):
        try:
            with open(ctx.host.path(src), "rb") as fh:
                data = fh.read()
        except FileNotFoundError:
            warnings.append("%s is not there, so its copy on the disk was not refreshed" % src)
            continue
        _put(os.path.join(dest, name), data, mode)
    try:  # the savepoint labels (5.9); none yet is normal
        with open(ctx.host.path(SAVEPOINTS_PATH), "rb") as fh:
            _put(os.path.join(mount_dir, SAVEPOINTS_ON_DISK), fh.read(), 0o644)
    except FileNotFoundError:
        pass
    for path, text in sorted(render_all(ctx.cfg).items()):
        _put(os.path.join(dest, GENERATED_DIR, os.path.basename(path)), text.encode("utf-8"), 0o644)
    put_manifests(ctx, mount_dir)
    try:
        history.export(ctx, os.path.join(dest, history.FILE_NAME))
    except (ProgramError, OSError) as exc:
        warnings.append("the history of commands was not copied to the disk (%s)" % exc)
    return warnings


def put_manifests(ctx: Context, mount_dir: str) -> None:
    """The recipe and the manifest of each savepoint of `home` that the disk has; a manifest of a savepoint the disk
    no longer has goes (ADR-0088, E.22)."""
    _put(os.path.join(mount_dir, TOOL_DIR, manifest.RECIPE_NAME), manifest.RECIPE.encode("utf-8"), 0o644)
    wanted = {manifest.file_name(stamp) for stamp in disk_savepoints(ctx, [manifest.SUBVOLUME])}
    there = os.path.join(mount_dir, manifest.ON_DISK)
    for name in sorted(wanted & set(manifest.local_names(ctx))):
        with open(ctx.host.path(os.path.join(manifest.LOCAL_DIR, name)), "rb") as fh:
            _put(os.path.join(there, name), fh.read(), 0o644)
    for name in sorted(set(os.listdir(there)) - wanted) if os.path.isdir(there) else []:
        os.remove(os.path.join(there, name))


def pending_removals(ctx: Context, target: Target) -> List[str]:
    """The savepoints `savepoint remove` removed from this machine while this disk was away (5.9)."""
    entry = load_state(ctx.host.path(STATE_PATH))["targets"].get(target.luks_uuid, {})
    names = entry.get("savepoints_to_remove", [])
    return [n for n in names if isinstance(n, str)] if isinstance(names, list) else []


def remove_savepoints(ctx: Context, names: List[str], subvolumes: List[str]) -> List[str]:
    """Delete the copies of these savepoints on the mounted disk; what is already gone is fine."""
    removed = []
    for name in names:
        for sv in subvolumes:
            path = os.path.join(target_dir(sv), "%s%s.%s" % (sv, SAVEPOINT_SUFFIX, name))
            if ctx.host.exists(path):
                ctx.runner.run(["btrfs", "subvolume", "delete", path], mutating=True)
                print("removed %s from the disk (savepoint remove %s)" % (path, name))
        removed.append(name)
    return removed


def newest_mirror(ctx: Context, subvolume: str) -> Optional[str]:
    """The name of the newest mirror snapshot of `subvolume` on the mounted disk, for the README (E.22)."""
    found = []
    for entry in ctx.host.listdir(target_dir(subvolume)) or []:
        parsed = parse_snapshot_name(entry)
        if parsed is not None and parsed.subvolume == subvolume:
            found.append((parsed.time, parsed.counter, entry))
    return max(found)[2] if found else None


def disk_savepoints(ctx: Context, subvolumes: List[str]) -> List[str]:
    """The savepoint timestamps present on the mounted disk."""
    found = set()
    for sv in subvolumes:
        for entry in ctx.host.listdir(target_dir(sv)) or []:
            parsed = parse_snapshot_name(entry)
            if parsed is not None and parsed.subvolume == sv + SAVEPOINT_SUFFIX:
                found.add(entry.split(".", 1)[1])
    return sorted(found)


def refuse_if_in_use(ctx: Context, target: Target, device: str) -> None:
    """A disk opened by hand under another name is being worked on: leave it alone and say how to finish (T-hands-off).
    Our own mapping left by an earlier run was released before (`release_stale`)."""
    held = open_mappings(ctx, device)
    if not held:
        return
    first = held[0]
    where = " and mounted at %s" % ", ".join(first.mountpoints) if first.mountpoints else ""
    finish = "".join("umount %s; " % m for m in first.mountpoints) + "cryptsetup close %s" % first.name
    raise Failure(f"%s (%s) is open by hand as %s%s; {NAME} does not touch a disk that is in use. When the work is "
                  f"done: %s. To keep {NAME} from starting during such work: %s, "
                  "and when done: %s" % (target.name, device, first.path, where, finish, HANDS_OFF, HANDS_ON))


def send_one(ctx: Context, target: Target, device: str) -> Sent:
    """Open, mount, verify, send, refresh. Whatever happens, the disk is not left mounted or open."""
    r = ctx.runner
    host = ctx.host
    cfg = ctx.cfg
    key = key_path(target.luks_uuid)
    if not host.exists(key):
        raise Failure("the key file %s of %s is missing, so the disk cannot be opened here (it is lost with the system "
                      "disk it was made on; a new installation adds a new one with `disk adopt`)" % (key, target.name))
    refuse_if_in_use(ctx, target, device)
    mount_dir = host.path(TARGET_MOUNT)
    # Read-only first: nothing is written to a disk until it has proved to be the enrolled one (D6, T-foreign).
    with luks_opened(ctx, device, MAPPING, key=key) as mapper, mounted(ctx, mapper, TARGET_MOUNT, "ro," + MOUNT_OPTIONS):
        fs_uuid = mounted_uuid(ctx, TARGET_MOUNT)
        check_marker(host.read_text(os.path.join(TARGET_MOUNT, MARKER)), target, fs_uuid)
        missing = [d for d in directories(cfg.subvolumes) if not host.exists(os.path.join(TARGET_MOUNT, d))]
        if missing:
            raise Failure("the disk %s lacks %s; it was not made by `disk enroll` for these subvolumes"
                          % (target.name, ", ".join(missing)))
        r.run(["mount", "-o", "remount,rw", TARGET_MOUNT], mutating=True)
        sent = Sent()
        sent.removed = remove_savepoints(ctx, pending_removals(ctx, target), cfg.subvolumes)
        btrbk(ctx, "clean")  # incomplete backups of an interrupted run
        sent.bundle, sent.capture_warnings, sent.image = capture_now(ctx)
        for verb, group in (("run", MIRROR_GROUP), ("resume", SAVEPOINT_GROUP)):
            with transfer.watch("%s: sending" % target.name):
                output = btrbk(ctx, verb, group)
            summary = parse_btrbk_summary(output)
            if summary.errors:
                raise Failure("btrbk reported errors:\n%s" % "\n".join(summary.errors[:5]))
            sent.full += summary.full
            sent.incremental += summary.incremental
            sent.deleted += summary.deleted
        sent.savepoints = disk_savepoints(ctx, cfg.subvolumes)
        sent.warnings = refresh_tool(ctx, mount_dir, target, sent.image)
        sent.usage = fs_usage(ctx, TARGET_MOUNT)
        return sent


def record_target(ctx: Context, target: Target, started: str, error: Optional[str], sent: Optional[Sent]) -> None:
    """The result of this run for this disk, in its own entry of `state.json` (5.6). The last success is kept when
    this run failed."""
    def mutate(state: Dict[str, Any]) -> None:
        entry = state["targets"].setdefault(target.luks_uuid, {})
        entry["name"] = target.name
        entry["last_attempt"] = started
        entry["last_ok"] = error is None
        entry["last_error"] = error
        if error is None and sent is not None:
            entry["last_success"] = started
            entry["snapshots_sent"] = sent.total
            entry["snapshots_full"] = sent.full
            entry["snapshots_deleted"] = sent.deleted
            entry["warnings"] = len(sent.warnings)
            entry["savepoints"] = sent.savepoints
            entry["savepoints_to_remove"] = [n for n in entry.get("savepoints_to_remove", []) if n not in sent.removed]
            entry.update(sent.usage)
    update_state(ctx.host.path(STATE_PATH), mutate)


def _connected(ctx: Context) -> List[Tuple[Target, str]]:
    present = luks_devices(ctx)
    return [(t, present[t.luks_uuid.lower()]) for t in ctx.cfg.targets if t.luks_uuid.lower() in present]


def planned_commands(target: Target, device: str) -> List[str]:
    key = key_path(target.luks_uuid)
    return [
        "cryptsetup open --key-file %s %s %s" % (key, device, MAPPING),
        "mount -o ro,%s /dev/mapper/%s %s   (read-only until the marker has been checked)" % (MOUNT_OPTIONS, MAPPING, TARGET_MOUNT),
        "mount -o remount,rw %s" % TARGET_MOUNT,
        "btrfs subvolume delete: the savepoints removed since the last send to this disk, if any",
        "btrbk -c %s clean" % BTRBK_CONF,
        f"{NAME} capture",
        "btrbk -c %s run %s     (the mirror snapshot, its transfer, the retention on both sides)" % (BTRBK_CONF, MIRROR_GROUP),
        "btrbk -c %s resume %s  (the savepoints the disk lacks)" % (BTRBK_CONF, SAVEPOINT_GROUP),
        "copy the tool, btrbk, the configuration and the generated files to %s/%s/" % (TARGET_MOUNT, TOOL_DIR),
        "umount %s; cryptsetup close %s" % (TARGET_MOUNT, MAPPING),
    ]


def _summary_line(sent: Sent) -> str:
    text = "sent %d snapshot(s) (%d full, %d incremental), %d removed by the retention" % (
        sent.total, sent.full, sent.incremental, sent.deleted)
    if "free_bytes" in sent.usage:
        text += "; %s free on the disk" % human_size(sent.usage["free_bytes"])
    return text


def cmd_send(ctx: Context, args: argparse.Namespace) -> int:
    cfg = ctx.cfg
    # The timer (and udev) run `send --if-connected`: no disk there is the usual case, not a failure (5.5, 8).
    if not cfg.targets:
        if args.if_connected:
            return EXIT_OK
        raise PreconditionError(f"no backup disk is enrolled; run `sudo {NAME} disk enroll <device>` first")
    require_btrbk_conf(ctx)
    connected = _connected(ctx)
    if not connected:
        if args.if_connected:
            return EXIT_OK
        raise PreconditionError("no enrolled backup disk is connected (enrolled: %s)" % ", ".join(t.name for t in cfg.targets))
    if ctx.runner.dry_run:
        for target, device in connected:
            print("%s (LUKS %s) is connected as %s; this would run:" % (target.name, target.luks_uuid, device))
            for line in planned_commands(target, device):
                print("  " + line)
        print("dry run: nothing was changed")
        return EXIT_OK
    release_stale(ctx)
    failures: List[str] = []
    for target, device in connected:
        started = stored_time(ctx.now())
        print("%s: sending to %s" % (target.name, device))
        try:
            sent = send_one(ctx, target, device)
        except (ProgramError, OSError) as exc:
            failures.append("%s: %s" % (target.name, exc))
            try:
                record_target(ctx, target, started, str(exc), None)
            except (ProgramError, OSError) as record_exc:  # the original error is the one to report
                log.warning("could not record the failure in %s: %s", STATE_PATH, record_exc)
            continue
        record_target(ctx, target, started, None, sent)
        record_local(ctx, started, sent.bundle, sent.capture_warnings)
        for w in sent.warnings:
            warn(w)
        print("%s: %s" % (target.name, _summary_line(sent)))
        print("%s: done, safe to unplug" % target.name)
        if cfg.user:
            notify_user(ctx, cfg.user, f"{NAME}: %s is backed up" % target.name,
                        "%s. Safe to unplug the disk." % _summary_line(sent))
    if failures:
        # A failed send fails its unit, and `OnFailure=` tells the person (E.16); no second notification here.
        raise Failure("%d of %d backup disk(s) failed:\n%s" % (len(failures), len(connected), "\n".join(failures)))
    off = None if args.if_connected else timer_problem(ctx, SEND_TIMER)  # a person ran this: nothing else tells them
    if off:
        warn(off)
    return EXIT_OK
