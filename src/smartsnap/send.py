"""`smartsnap send` (spec 5.5, E.16): move the snapshots to every enrolled backup disk that is connected.

Started by udev when an enrolled disk appears (E.8), or by hand. For each connected enrolled disk, in one process
and with the cleanup in `finally`: open it with its key file, mount it read-only, check that it is the disk that
was enrolled, only then make it writable, let btrbk remove incomplete backups and send what is missing, refresh the
copy of the tool on the disk, record the result, unmount, close, tell the person it is safe to unplug.
"""
from __future__ import annotations

import argparse
import dataclasses
import logging
import os
from typing import Any, Dict, List, Optional, Tuple

from .blockdev import luks_devices
from .config import Target
from .context import Context, fs_usage
from .errors import EXIT_OK, Failure, PreconditionError, SmartsnapError
from .files import atomic_write
from .notify import notify_user
from .parsers import parse_btrbk_summary
from .render import BTRBK_BIN, CONFIG_DIR, INSTALL_BIN, TARGET_MOUNT, render_all
from .runner import tail
from .state import STATE_PATH, update_state
from .target import MARKER, MOUNT_OPTIONS, TOOL_DIR, check_marker, directories, key_path
from .ui import human_size

log = logging.getLogger("smartsnap")

SEND_CONF = os.path.join(CONFIG_DIR, "btrbk-send.conf")
MAPPING = "smartsnap-target"  # /dev/mapper/<this>: the opened backup disk (`disk enroll` uses its own name)
GENERATED_DIR = "generated"   # under smartsnap/ on the disk: the btrbk configs, the units, the udev rule


@dataclasses.dataclass
class Sent:
    full: int = 0
    incremental: int = 0
    deleted: int = 0
    usage: Dict[str, int] = dataclasses.field(default_factory=dict)  # used_bytes, free_bytes after the transfer
    warnings: List[str] = dataclasses.field(default_factory=list)

    @property
    def total(self) -> int:
        return self.full + self.incremental


def _stamp(ctx: Context) -> str:
    return ctx.now().strftime("%Y-%m-%dT%H:%M:%SZ")


def _soft(ctx: Context, cmd: List[str]) -> bool:
    """Run a cleanup command; a failure is logged and never raised (it must not hide the real error)."""
    try:
        res = ctx.runner.run(cmd, mutating=True, check=False)
    except SmartsnapError as exc:
        log.warning("`%s` failed: %s", " ".join(cmd), exc)
        return False
    if res.returncode != 0:
        log.warning("`%s` failed: %s", " ".join(cmd), tail(res.stderr, 1))
        return False
    return True


def _release(ctx: Context, mounted: bool, opened: bool) -> None:
    """Unmount and close what was mounted and opened. A mount that will not go (a disk pulled out during the
    transfer leaves one that answers with errors) is detached lazily, or the mapping could not be closed."""
    if mounted and not _soft(ctx, ["umount", TARGET_MOUNT]):
        _soft(ctx, ["umount", "-l", TARGET_MOUNT])
    if opened:
        _soft(ctx, ["cryptsetup", "close", MAPPING])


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


def refresh_tool(ctx: Context, mount_dir: str) -> List[str]:
    """Copy the tool, btrbk, the configuration and the generated files to `smartsnap/` on the disk, so that a new
    system can be restored from the disk alone (spec 4.2). Returns what could not be copied, as warnings."""
    dest = os.path.join(mount_dir, TOOL_DIR)
    warnings: List[str] = []
    for src, name, mode in ((INSTALL_BIN, "smartsnap", 0o755), (BTRBK_BIN, "btrbk", 0o755), (ctx.config_path, "config.toml", 0o644)):
        try:
            with open(ctx.host.path(src), "rb") as fh:
                data = fh.read()
        except FileNotFoundError:
            warnings.append("%s is not there, so its copy on the disk was not refreshed" % src)
            continue
        _put(os.path.join(dest, name), data, mode)
    for path, text in sorted(render_all(ctx.cfg).items()):
        _put(os.path.join(dest, GENERATED_DIR, os.path.basename(path)), text.encode("utf-8"), 0o644)
    return warnings


def _btrbk(ctx: Context, verb: str) -> str:
    """One btrbk command on the send configuration; its output is shown, a failure is an error."""
    res = ctx.runner.run(["btrbk", "-c", SEND_CONF, verb], mutating=True, check=False)
    if res.stdout.strip():
        print(res.stdout.rstrip())
    if res.returncode != 0:
        raise Failure("btrbk %s failed (exit %d):\n%s" % (verb, res.returncode, tail(res.stderr or res.stdout, 8)))
    return res.stdout


def send_one(ctx: Context, target: Target, device: str) -> Sent:
    """Open, mount, verify, send, refresh. Whatever happens, the disk is not left mounted or open."""
    r = ctx.runner
    host = ctx.host
    cfg = ctx.cfg
    key = key_path(target.luks_uuid)
    if not host.exists(key):
        raise Failure("the key file %s of %s is missing, so the disk cannot be opened here (it is lost with the system "
                      "disk it was made on; a new installation adds a new one with `disk adopt`)" % (key, target.name))
    mapper = "/dev/mapper/" + MAPPING
    mount_dir = host.path(TARGET_MOUNT)
    opened = mounted = False
    try:
        r.run(["cryptsetup", "open", "--key-file", key, device, MAPPING], mutating=True)
        opened = True
        os.makedirs(mount_dir, exist_ok=True)
        # Read-only first: nothing is written to a disk until it has proved to be the enrolled one (D6, T-foreign).
        r.run(["mount", "-o", "ro," + MOUNT_OPTIONS, mapper, TARGET_MOUNT], mutating=True)
        mounted = True
        fs_uuid = r.run(["findmnt", "-n", "-o", "UUID", "-M", TARGET_MOUNT]).stdout.strip()
        check_marker(host.read_text(os.path.join(TARGET_MOUNT, MARKER)), target, fs_uuid)
        missing = [d for d in directories(cfg.subvolumes) if not host.exists(os.path.join(TARGET_MOUNT, d))]
        if missing:
            raise Failure("the disk %s lacks %s; it was not made by `disk enroll` for these subvolumes"
                          % (target.name, ", ".join(missing)))
        r.run(["mount", "-o", "remount,rw", TARGET_MOUNT], mutating=True)
        _btrbk(ctx, "clean")  # incomplete backups of an interrupted run
        summary = parse_btrbk_summary(_btrbk(ctx, "resume"))
        if summary.errors:
            raise Failure("btrbk reported errors:\n%s" % "\n".join(summary.errors[:5]))
        sent = Sent(summary.full, summary.incremental, summary.deleted)
        sent.warnings = refresh_tool(ctx, mount_dir)
        sent.usage = fs_usage(ctx, TARGET_MOUNT)
        return sent
    finally:
        _release(ctx, mounted, opened)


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
        "btrbk -c %s clean" % SEND_CONF,
        "btrbk -c %s resume" % SEND_CONF,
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
    if not cfg.targets:
        raise PreconditionError("no backup disk is enrolled; run `smartsnap disk enroll <device>` first")
    if not ctx.host.exists(SEND_CONF):
        raise PreconditionError("%s does not exist; run `smartsnap install` first" % SEND_CONF)
    connected = _connected(ctx)
    if not connected:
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
        started = _stamp(ctx)
        print("%s: sending to %s" % (target.name, device))
        try:
            sent = send_one(ctx, target, device)
        except (SmartsnapError, OSError) as exc:
            failures.append("%s: %s" % (target.name, exc))
            try:
                record_target(ctx, target, started, str(exc), None)
            except (SmartsnapError, OSError) as record_exc:  # the original error is the one to report
                log.warning("could not record the failure in %s: %s", STATE_PATH, record_exc)
            continue
        record_target(ctx, target, started, None, sent)
        for w in sent.warnings:
            print("warning: %s" % w)
        print("%s: %s" % (target.name, _summary_line(sent)))
        print("%s: done, safe to unplug" % target.name)
        if cfg.user:
            notify_user(ctx, cfg.user, "smartsnap: %s is backed up" % target.name,
                        "%s. Safe to unplug the disk." % _summary_line(sent))
    if failures:
        # A failed send fails its unit, and `OnFailure=` tells the person (E.16); no second notification here.
        raise Failure("%d of %d backup disk(s) failed:\n%s" % (len(failures), len(connected), "\n".join(failures)))
    return EXIT_OK
