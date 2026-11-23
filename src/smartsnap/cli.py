"""Command line (spec section 8, E.4, E.10): the parser, the command table, and `main`, the one place
where errors become exit codes."""
from __future__ import annotations

import argparse
import datetime
import logging
import os
import socket
import sys
from typing import Any, Callable, Dict, Optional, Sequence

from . import __version__
from . import lock as lockmod
from .capture import DEFAULT_BUNDLE_DIR, cmd_capture
from .check import cmd_check
from .config import DEFAULT_CONFIG_PATH, load_config
from .context import Context, Host
from .disk import cmd_disk_adopt, cmd_disk_enroll, cmd_disk_list, cmd_disk_remove
from .errors import EXIT_FAILED, SmartsnapError
from .exclude import cmd_exclude_add, cmd_exclude_list
from .install import cmd_install
from .notify import cmd_notify
from .preflight import require_preflight
from .runner import Runner
from .send import cmd_send
from .restore_path import cmd_restore_path
from .restore_system import cmd_restore_system
from .savepoint import cmd_savepoint_create, cmd_savepoint_list, cmd_savepoint_remove
from .snapshots import cmd_list
from .status import cmd_status

log = logging.getLogger("smartsnap")

# What `main` does before a command runs. Every command takes one of these profiles; a command that
# needs a different combination later gets its own dict, not a new mechanism.
#   preflight: the checks of spec 2.3 (Bazzite layout, root, btrbk)
#   config:    load and validate config.toml; without it ctx.cfg is None
#   lock:      hold the smartsnap lock (lock.py), skipped in --dry-run
#   skip_checks: names of preflight checks (preflight.CHECKS) this profile does not need
#   lock_wait: seconds to wait for the lock instead of refusing at once (the scheduled send)
READS = {"preflight": True, "config": True, "lock": False}       # looks at the system, changes nothing
CHANGES = {"preflight": True, "config": True, "lock": True}      # changes the system or its backups
PORTABLE = {"preflight": False, "config": False, "lock": False}  # spec D8: any Linux, Python 3.9, no config
# `install` puts btrbk on a system that lacks it, so it cannot require it up front; it checks it itself.
INSTALL = {"preflight": True, "config": True, "lock": True, "skip_checks": ("btrbk",)}
# `send` is started by udev when a disk is plugged in and by the daily timer, so an `exclude add` or a `capture`
# that happens to be going (a copy of a large directory can take minutes) is no reason to fail and notify: it
# waits for the lock. Spec E.12, E.16.
SEND = {"preflight": True, "config": True, "lock": True, "lock_wait": 600}
# `savepoint create` is typed before something risky; a send in progress is waited for, not a refusal (Q16, 5.9).
SAVEPOINT = {"preflight": True, "config": True, "lock": True, "lock_wait": 600}
# `notify` is what tells the person that something failed, so it must not depend on anything that may be
# the thing that failed: no preflight, no lock, and it reads the configuration itself and survives its absence.
NOTIFY = {"preflight": False, "config": False, "lock": False}
# `restore system` runs on a fresh installation, which has neither config.toml nor the pool mounted: it reads the old
# machine's configuration from the backup disk and runs the preflight and the pool step itself (spec E.21, Q22).
RESTORE = {"preflight": False, "config": False, "lock": True}


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="smartsnap", description="Snapshots and restore for Bazzite, on top of btrbk.")
    p.add_argument("--version", action="version", version="smartsnap " + __version__)
    p.add_argument("-v", "--verbose", action="store_true", help="log every external command")
    p.add_argument("--dry-run", action="store_true", help="run read-only commands, change nothing")
    p.add_argument("--config", default=DEFAULT_CONFIG_PATH, help="path of config.toml (default: %(default)s)")
    # -v and --dry-run are also accepted after the command (spec section 8 writes them there).
    # SUPPRESS keeps a value given before the command from being overwritten by the default.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("-v", "--verbose", action="store_true", default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    common.add_argument("--dry-run", action="store_true", default=argparse.SUPPRESS, help=argparse.SUPPRESS)

    def group(subparsers: Any, name: str, dest: str, metavar: str, help: str) -> Any:
        """A command that only holds subcommands (`disk`, `exclude`, `restore`)."""
        g = subparsers.add_parser(name, help=help, parents=[common])
        gsub = g.add_subparsers(dest=dest, metavar=metavar)
        gsub.required = True
        return gsub

    def command(subparsers: Any, name: str, handler: Callable, profile: Dict[str, bool], help: Optional[str],
                full_name: Optional[str] = None) -> argparse.ArgumentParser:
        # `help=None` makes a hidden command: argparse lists a subcommand only if `help` is passed at all
        # (`help=argparse.SUPPRESS` prints "==SUPPRESS==" instead of hiding it).
        kwargs: Dict[str, Any] = {"parents": [common]}
        if help is not None:
            kwargs["help"] = help
        c = subparsers.add_parser(name, **kwargs)
        c.set_defaults(handler=handler, profile=profile, command_name=full_name or name)
        return c

    sub = p.add_subparsers(dest="command", metavar="COMMAND")
    sub.required = True

    inst = command(sub, "install", cmd_install, INSTALL, "install tools, configs and units")
    inst.add_argument("--enable-timers", action="store_true", help="also enable the send and check timers")
    inst.add_argument("--keep-btrbk-timer", action="store_true", help="leave an enabled btrbk.timer enabled")
    inst.add_argument("--yes", action="store_true", help="take the choices as they are (defaults and flags) "
                                                         "without asking")

    disk = group(sub, "disk", "disk_command", "ACTION", "manage backup disks")
    enroll = command(disk, "enroll", cmd_disk_enroll, CHANGES, "format a disk as an encrypted backup disk (erases it)",
                     "disk enroll")
    enroll.add_argument("device")
    enroll.add_argument("--name", help="the name in config.toml (default: disk- and the start of the LUKS UUID)")
    enroll.add_argument("--passphrase-file", metavar="FILE",
                        help="read the passphrase from this private file instead of asking (for scripts and tests)")
    adopt = command(disk, "adopt", cmd_disk_adopt, CHANGES, "make a backup disk of an earlier installation this "
                    "machine's (no formatting)", "disk adopt")
    adopt.add_argument("device")
    adopt.add_argument("--passphrase-file", metavar="FILE", help="read the disk's passphrase from this private file")
    command(disk, "remove", cmd_disk_remove, CHANGES, "stop using an enrolled backup disk (the disk is not touched)",
            "disk remove").add_argument("name")
    command(disk, "list", cmd_disk_list, READS, "list enrolled disks", "disk list")

    excl = group(sub, "exclude", "exclude_command", "ACTION", "exclude directories via nested subvolumes")
    e = command(excl, "add", cmd_exclude_add, CHANGES, "turn a directory into an excluded nested subvolume",
                "exclude add")
    e.add_argument("path")
    e.add_argument("--nocow", action="store_true", help="files created later in it are not copy-on-write (VM disks)")
    e.add_argument("--keep-old", action="store_true",
                   help="keep the old directory (renamed) instead of removing it after verification")
    e.add_argument("--yes", action="store_true", help="answer the Steam safeguard question with yes")
    command(excl, "list", cmd_exclude_list, READS, "list exclusions", "exclude list")

    cap = command(sub, "capture", cmd_capture, CHANGES, "write the capture bundle")
    cap.add_argument("--bundle-dir", default=DEFAULT_BUNDLE_DIR, help=argparse.SUPPRESS)  # test use
    sp = group(sub, "savepoint", "savepoint_command", "ACTION", "snapshots kept until you remove them")
    spc = command(sp, "create", cmd_savepoint_create, SAVEPOINT, "take a savepoint now", "savepoint create")
    spc.add_argument("label", nargs="?", help="why, shown by `savepoint list`")
    command(sp, "list", cmd_savepoint_list, READS, "list savepoints", "savepoint list")
    command(sp, "remove", cmd_savepoint_remove, CHANGES, "remove a savepoint here and, at its next send, on the disk",
            "savepoint remove").add_argument("name")
    snd = command(sub, "send", cmd_send, SEND, "mirror the current state to the connected backup disk")
    snd.add_argument("--if-connected", action="store_true", help="no enrolled disk connected is not an error (the timer)")
    command(sub, "check", cmd_check, READS, "warn about stale backups and low space")
    notify = command(sub, "notify", cmd_notify, NOTIFY, None)  # hidden: started by the OnFailure= units
    notify.add_argument("--unit", required=True)
    command(sub, "status", cmd_status, READS, "show last results").add_argument("--json", action="store_true")

    ls = command(sub, "list", cmd_list, PORTABLE, "list snapshots")
    ls.add_argument("--backup-root", metavar="DIR")
    ls.add_argument("--json", action="store_true")

    restore = group(sub, "restore", "restore_command", "WHAT", "restore a path or a whole system")
    rp = command(restore, "path", cmd_restore_path, PORTABLE, "restore a file or directory from a snapshot", "restore path")
    rp.add_argument("path")
    rp.add_argument("--date")
    rp.add_argument("--from", dest="source", choices=("local", "target"))
    rp.add_argument("--to", metavar="DIR")
    rp.add_argument("--backup-root", metavar="DIR")
    rs = command(restore, "system", cmd_restore_system, RESTORE, "restore a full state onto a fresh installation",
                 "restore system")
    where = rs.add_mutually_exclusive_group(required=True)
    where.add_argument("--backup-root", metavar="DIR", help="the backup disk, opened and mounted by hand")
    where.add_argument("--device", metavar="DEV", help="the backup disk's partition: the tool opens and mounts it (E.21)")
    rs.add_argument("--passphrase-file", metavar="FILE", help="with --device: read the passphrase from this private file")
    rs.add_argument("--reboot", action="store_true", help="reboot without asking where the restore needs it (A6, B9)")
    rs.add_argument("--date")
    rs.add_argument("--etc-take", metavar="PATH", action="append", help="take this /etc file from the backup (7.6)")
    rs.add_argument("--etc-keep", metavar="PATH", action="append", help="keep this /etc file of the fresh system (7.6)")
    rs.add_argument("--var-take", metavar="DIR", action="append", help="take this /var directory from the backup (7.5)")
    rs.add_argument("--var-keep", metavar="DIR", action="append", help="keep this /var directory of the fresh system (7.5)")
    rs.add_argument("--flatpak-skip", metavar="APP", action="append",
                    help="do not install this system Flatpak of the backup in step C2 (7.7)")
    return p


def make_context(args: argparse.Namespace) -> Context:
    return Context(
        runner=Runner(dry_run=args.dry_run),
        host=Host("/"),
        cfg=load_config(args.config) if args.profile["config"] else None,
        euid=os.geteuid(),
        environ=dict(os.environ),
        now=lambda: datetime.datetime.now(datetime.timezone.utc),
        hostname=socket.gethostname(),
        config_path=args.config,
    )


def run_command(args: argparse.Namespace) -> int:
    ctx = make_context(args)
    if args.profile["preflight"]:
        require_preflight(ctx, args.profile.get("skip_checks", ()))
    if args.profile["lock"] and not args.dry_run:
        with lockmod.exclusive(lockmod.LOCK_PATH, args.command_name, args.profile.get("lock_wait", 0)):
            return args.handler(ctx, args)
    return args.handler(ctx, args)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)  # usage errors exit with 2
    logging.basicConfig(format="smartsnap: %(message)s", level=logging.DEBUG if args.verbose else logging.INFO)
    try:
        return run_command(args)
    except SmartsnapError as exc:
        print("smartsnap: error: %s" % exc, file=sys.stderr)
        return exc.exit_code
    except OSError as exc:
        # A file operation that no command anticipated. Commands that leave the system between two
        # states catch errors at those points themselves and say what state it is in (spec E.10).
        log.debug("unexpected error", exc_info=True)
        print("smartsnap: error: %s" % exc, file=sys.stderr)
        return EXIT_FAILED
    except KeyboardInterrupt:
        print("smartsnap: interrupted", file=sys.stderr)
        return EXIT_FAILED
