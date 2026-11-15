"""Command line (spec section 8, E.4): the parser, the context, and the boundary that turns errors into exit codes."""
from __future__ import annotations

import argparse
import datetime
import logging
import os
import socket
import sys
from typing import Any, Callable, Optional, Sequence

from . import __version__
from .capture import DEFAULT_BUNDLE_DIR, cmd_capture
from .config import DEFAULT_CONFIG_PATH, load_config
from .context import Context, Host
from .errors import EXIT_FAILED, EXIT_PRECONDITION, SmartsnapError
from .exclude import cmd_exclude_add, cmd_exclude_list
from .preflight import require_preflight
from .runner import Runner


def _stub(milestone: str) -> Callable[[Context, argparse.Namespace], int]:
    def handler(ctx: Context, args: argparse.Namespace) -> int:
        print("smartsnap: '%s' is not implemented yet (milestone %s)" % (args.command_name, milestone), file=sys.stderr)
        return EXIT_PRECONDITION
    return handler


# (command name, handler, milestone, needs preflight)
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
    sub = p.add_subparsers(dest="command", metavar="COMMAND")
    sub.required = True

    def add(name: str, handler: Callable, milestone: str, preflight: bool = True, **kw: Any) -> argparse.ArgumentParser:
        sp = sub.add_parser(name, parents=[common], **kw)
        sp.set_defaults(handler=handler, milestone=milestone, preflight=preflight, command_name=name)
        return sp

    add("install", _stub("M2"), "M2", help="install tools, configs and units")

    disk = add("disk", _stub("M2"), "M2", help="manage backup disks")
    dsub = disk.add_subparsers(dest="disk_command", metavar="ACTION")
    dsub.required = True
    for act in ("enroll", "adopt"):
        d = dsub.add_parser(act, help="%s a backup disk" % act, parents=[common])
        d.add_argument("device")
        d.set_defaults(handler=_stub("M2"), milestone="M2", preflight=True, command_name="disk " + act)
    d = dsub.add_parser("list", help="list enrolled disks", parents=[common])
    d.set_defaults(handler=_stub("M2"), milestone="M2", preflight=True, command_name="disk list")

    excl = add("exclude", _stub("M2"), "M2", help="exclude directories via nested subvolumes")
    esub = excl.add_subparsers(dest="exclude_command", metavar="ACTION")
    esub.required = True
    e = esub.add_parser("add", help="turn a directory into an excluded nested subvolume", parents=[common])
    e.add_argument("path")
    e.add_argument("--nocow", action="store_true", help="files created later in it are not copy-on-write (VM disks)")
    e.add_argument("--keep-old", action="store_true",
                   help="keep the old directory (renamed) instead of removing it after verification")
    e.add_argument("--yes", action="store_true", help="answer the Steam safeguard question with yes")
    e.set_defaults(handler=cmd_exclude_add, milestone="M2", preflight=True, command_name="exclude add")
    e = esub.add_parser("list", help="list exclusions", parents=[common])
    e.set_defaults(handler=cmd_exclude_list, milestone="M2", preflight=True, command_name="exclude list")

    cap = add("capture", cmd_capture, "M1", help="write the capture bundle")
    cap.add_argument("--bundle-dir", default=DEFAULT_BUNDLE_DIR, help=argparse.SUPPRESS)  # test use
    add("snapshot", _stub("M2"), "M2", help="capture, then take local snapshots")
    add("send", _stub("M2"), "M2", help="send snapshots to the enrolled backup disk")
    add("check", _stub("M2"), "M2", help="warn about stale backups and low space")
    st = add("status", _stub("M3"), "M3", help="show last results")
    st.add_argument("--json", action="store_true")
    add("space", _stub("M3"), "M3", help="show space held by snapshots")

    ls = add("list", _stub("M3"), "M3", preflight=False, help="list snapshots")
    ls.add_argument("--backup-root", metavar="DIR")
    ls.add_argument("--json", action="store_true")

    restore = add("restore", _stub("M3"), "M3", preflight=False, help="restore a path or a whole system")
    rsub = restore.add_subparsers(dest="restore_command", metavar="WHAT")
    rsub.required = True
    rp = rsub.add_parser("path", help="restore a file or directory from a snapshot", parents=[common])
    rp.add_argument("path")
    rp.add_argument("--date")
    rp.add_argument("--from", dest="source", choices=("local", "target"))
    rp.add_argument("--to", metavar="DIR")
    rp.add_argument("--backup-root", metavar="DIR")
    rp.set_defaults(handler=_stub("M3"), milestone="M3", preflight=False, command_name="restore path")
    rs = rsub.add_parser("system", help="restore a full state onto a fresh installation", parents=[common])
    rs.add_argument("--backup-root", metavar="DIR", required=True)
    rs.add_argument("--date")
    rs.set_defaults(handler=_stub("M5"), milestone="M5", preflight=True, command_name="restore system")
    return p


def make_context(args: argparse.Namespace) -> Context:
    return Context(
        runner=Runner(dry_run=args.dry_run),
        host=Host("/"),
        cfg=load_config(args.config),
        euid=os.geteuid(),
        environ=dict(os.environ),
        now=lambda: datetime.datetime.now(datetime.timezone.utc),
        hostname=socket.gethostname(),
        config_path=args.config,
    )


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)  # usage errors exit with 2
    logging.basicConfig(format="smartsnap: %(message)s", level=logging.DEBUG if args.verbose else logging.INFO)
    try:
        ctx = make_context(args)
        if args.preflight:
            require_preflight(ctx)
        return args.handler(ctx, args)
    except SmartsnapError as exc:
        print("smartsnap: error: %s" % exc, file=sys.stderr)
        return exc.exit_code
    except KeyboardInterrupt:
        print("smartsnap: interrupted", file=sys.stderr)
        return EXIT_FAILED

