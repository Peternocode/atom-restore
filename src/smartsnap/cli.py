"""Command line (spec section 8, E.4, E.10): the parser, the command table, and `main`, the one place
where errors become exit codes."""
from __future__ import annotations

import argparse
import datetime
import logging
import contextlib
import os
import signal
import socket
import sys
import textwrap
import threading
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, Tuple

from . import NAME, version
from . import blackbox, history, lock as lockmod
from .capture import cmd_capture
from .check import cmd_check
from .config import DEFAULT_CONFIG_PATH, load_config
from .context import Context, Host
from .differences import cmd_differences
from .disk import cmd_disk_adopt, cmd_disk_enroll, cmd_disk_list, cmd_disk_remove
from .errors import EXIT_FAILED, EXIT_USAGE, ProgramError
from .exclude import cmd_exclude_add, cmd_exclude_list, cmd_exclude_remove
from .install import cmd_install
from .notify import cmd_notify
from .preflight import require_preflight
from .render import BUNDLE_DIR
from .runner import full_disk_note, Runner
from .send import cmd_send
from .restore_path import cmd_restore_path
from .restore_gate import hold_terminal
from .restore_system import cmd_restore_system
from .settings import cmd_config_list, cmd_config_set, settable
from .savepoint import cmd_savepoint_create, cmd_savepoint_list, cmd_savepoint_remove, resolve_remove
from .snapshots import cmd_list
from .status import cmd_status

log = logging.getLogger(NAME)

# What `main` does before a command runs. Every command takes one of these profiles; a command that
# needs a different combination later gets its own dict, not a new mechanism.
#   preflight: the checks of spec 2.3 (Bazzite layout, root, btrbk)
#   config:    load and validate config.json; without it ctx.cfg is None
#   lock:      hold the lock of the program (lock.py), skipped in --dry-run
#   skip_checks: names of preflight checks (preflight.CHECKS) this profile does not need
#   history:   write the command into the history (ADR-0146)
#   lock_wait: seconds to wait for the lock instead of refusing at once (the scheduled send)
READS = {"preflight": True, "config": True, "lock": False}       # looks at the system, changes nothing
CHANGES = {"preflight": True, "config": True, "lock": True, "history": True}  # changes the system or its backups
PORTABLE = {"preflight": False, "config": False, "lock": False}  # spec D8: any Linux, Python 3.9, no config
VIEWS = {"preflight": False, "config": True, "lock": False}     # reads only files anyone may read: no root (5.9)
# `install` puts btrbk on a system that lacks it, so it cannot require it up front; it checks it itself.
INSTALL = {"preflight": True, "config": True, "lock": True, "history": True, "skip_checks": ("btrbk",)}
# `send` is started by udev when a disk is plugged in and by its timer, so an `exclude add` or a `capture`
# that happens to be going (a copy of a large directory can take minutes) is no reason to fail and notify: it
# waits for the lock. Spec E.12, E.16.
SEND = {"preflight": True, "config": True, "lock": True, "history": True, "lock_wait": 600}
# `savepoint create` is typed before something risky; a send in progress is waited for, not a refusal (Q16, 5.9).
SAVEPOINT = {"preflight": True, "config": True, "lock": True, "history": True, "lock_wait": 600}
# `notify` is what tells the person that something failed, so it must not depend on anything that may be
# the thing that failed: no preflight, no lock, and it reads the configuration itself and survives its absence.
NOTIFY = {"preflight": False, "config": False, "lock": False}
# `restore system` runs on a fresh installation, which has neither config.json nor the pool mounted: it reads the old
# machine's configuration from the backup disk and runs the preflight and the pool step itself (spec E.21, Q22).
RESTORE = {"preflight": False, "config": False, "lock": True, "history": True}


# `help` prints text and changes nothing: like PORTABLE it needs neither the checks nor the configuration.
HELP = {"preflight": False, "config": False, "lock": False}

# The overview that the bare command, `help` and `--help` print (section 8): the commands by task.
# A command declared with one of these sections is listed there, in the order declared; one without (`capture`,
# which `send` runs, the hidden `notify`, and `help` itself) is not. The names say the task, never a period that
# the configuration can change.
SECTIONS = ("set up", "back up", "inspect", "restore")
OVERVIEW_EXAMPLES = (
    f"sudo {NAME} send",
    f"sudo {NAME} savepoint create before-driver-update",
    f"sudo {NAME} restore path ~/Documents/report.odt --date 2026-11-20",
)
WIDTH = 79


def _fill(text: str) -> str:
    return "\n\n".join(textwrap.fill(part, WIDTH) for part in text.split("\n\n"))


def _examples(examples: Sequence[str]) -> str:
    return "examples:\n" + "".join("  %s\n" % e for e in examples)


class OverviewParser(argparse.ArgumentParser):
    """The top-level parser. Its help is the overview: the commands grouped by task with their one-line help, the
    global options, examples and where to look next, instead of argparse's one flat list of every command."""

    overview: List[Tuple[str, str, str]] = []  # (section, command, help), filled by build_parser

    def format_help(self, *args: Any, **kwargs: Any) -> str:  # Python 3.15 passes a formatter, unused here
        width = max(len(name) for _, name, _ in self.overview) + 2
        out = [self.description or "", "", self.format_usage().rstrip("\n")]
        for section in SECTIONS:
            out += ["", section + ":"]
            out += ["  %-*s%s" % (width, name, text) for s, name, text in self.overview if s == section]
        formatter = self._get_formatter()
        formatter.start_section("options")
        formatter.add_arguments(self._optionals._group_actions)
        formatter.end_section()
        out += ["", formatter.format_help().rstrip("\n"), "", _examples(OVERVIEW_EXAMPLES).rstrip("\n"), "",
                f"Run '{NAME} help COMMAND' for the options and examples of a command."]
        return "\n".join(out) + "\n"


class CommandParser(argparse.ArgumentParser):
    """The parser of a command or a group. `help` in the place of an action is answered with the form of help that
    exists, `help GROUP` (section 8), instead of argparse's list of choices."""

    def error(self, message: str) -> Any:  # -> NoReturn
        if "invalid choice: 'help'" in message or "invalid choice: help " in message:
            words = self.prog.split(" ", 1)[1]
            self.print_usage(sys.stderr)
            self.exit(EXIT_USAGE, f"%s: error: 'help' is not an action; run '{NAME} help %s' or "
                                  f"'{NAME} help %s ACTION'\n" % (self.prog, words, words))
        super().error(message)


def cmd_help(ctx: Context, args: argparse.Namespace) -> int:
    """`help [COMMAND...]` is `COMMAND... --help`, so the two can never differ; no command is the overview."""
    args.parser.parse_args(list(args.topic) + ["--help"])  # prints and exits 0; an unknown command exits 2
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = OverviewParser(prog=NAME, description="Back up and restore the working state of a Bazzite system "
                                                     "(data, /etc, applications), on top of btrbk.")
    p.overview = []
    p.groups = {}    # name: (parser, dest of its action), for `main` to print the help of a group without one
    p.commands = {}  # full name: parser, for `main` to report left-over words with the usage of their command
    p.add_argument("--version", action="version", version=f"{NAME} " + version())
    p.add_argument("-v", "--verbose", action="store_true", help="log every external command")
    p.add_argument("--dry-run", action="store_true", help="show what would be done, change nothing")
    p.add_argument("--config", metavar="FILE", default=DEFAULT_CONFIG_PATH,
                   help="the configuration file (default: %(default)s)")
    # -v and --dry-run are also accepted after the command (spec section 8 writes them there).
    # SUPPRESS keeps a value given before the command from being overwritten by the default.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("-v", "--verbose", action="store_true", default=argparse.SUPPRESS, help=argparse.SUPPRESS)
    common.add_argument("--dry-run", action="store_true", default=argparse.SUPPRESS, help=argparse.SUPPRESS)

    def parser(subparsers: Any, name: str, help: Optional[str], description: str, examples: Sequence[str],
               section: Optional[str], full_name: str, epilog: Optional[str] = None,
               usage: Optional[str] = None) -> argparse.ArgumentParser:
        # `help=None` makes a hidden command: argparse lists a subcommand only if `help` is passed at all
        # (`help=argparse.SUPPRESS` prints "==SUPPRESS==" instead of hiding it).
        kwargs: Dict[str, Any] = {"parents": [common], "formatter_class": argparse.RawDescriptionHelpFormatter,
                                  "description": _fill(description) if description else None,
                                  "epilog": _examples(examples) if examples else epilog, "usage": usage}
        if help is not None:
            kwargs["help"] = help
        if section is not None:
            assert help is not None and section in SECTIONS, name
            p.overview.append((section, full_name, help))
        return subparsers.add_parser(name, **kwargs)

    def group(subparsers: Any, name: str, dest: str, metavar: str, help: str, description: str,
              section: Optional[str] = None) -> Any:
        """A command that only holds subcommands (`disk`, `exclude`, `savepoint`, `restore`)."""
        g = parser(subparsers, name, help, description, (), section, name,
                   epilog=f"Run '{NAME} help %s %s' for the options and examples of an action." % (name, metavar))
        gsub = g.add_subparsers(dest=dest, metavar=metavar, title="actions")
        p.groups[name] = (g, dest)  # not required: without an action, `main` prints this help (section 8)
        return gsub

    def command(subparsers: Any, name: str, handler: Callable, profile: Dict[str, bool], help: Optional[str],
                full_name: Optional[str] = None, description: str = "", examples: Sequence[str] = (),
                section: Optional[str] = None, resolve: Optional[Callable] = None,
                usage: Optional[str] = None) -> argparse.ArgumentParser:
        c = parser(subparsers, name, help, description, examples, section, full_name or name, usage=usage)
        c.set_defaults(handler=handler, profile=profile, command_name=full_name or name, resolve=resolve)
        p.commands[full_name or name] = c
        return c

    # the commands are plain parsers: by default a subparser is of its parent's class, here the overview
    sub = p.add_subparsers(dest="command", metavar="COMMAND", parser_class=CommandParser)
    sub.required = True

    inst = command(sub, "install", cmd_install, INSTALL, "install tools, configs and units", section="set up",
                   description="Copy this file and btrbk to /usr/local/bin, write the configuration (an existing "
                   "config.json keeps its values and gets the user if it names none), the btrbk configuration, the systemd units and the "
                   "udev rule. The plan is shown before anything is written, with two choices: disable an enabled "
                   "btrbk.timer, and enable the send and check timers. Run it again after an update: files that "
                   "are already right are left alone.\n\nRun it from the built file, not from the sources.",
                   examples=(f"sudo ./{NAME} install", f"sudo ./{NAME} install --enable-timers --yes"))
    inst.add_argument("--enable-timers", action="store_true", help="also enable the send and check timers")
    inst.add_argument("--keep-btrbk-timer", action="store_true", help="leave an enabled btrbk.timer enabled")
    inst.add_argument("--yes", action="store_true", help="take the choices as they are (defaults and flags) "
                                                         "without asking")

    disk = group(sub, "disk", "disk_command", "ACTION", "manage backup disks", section="set up",
                 description="Backup disks are encrypted (LUKS2) and known by their UUID. A disk that was never "
                 "enrolled is ignored, whatever it holds.")
    enroll = command(disk, "enroll", cmd_disk_enroll, CHANGES, "format a disk as an encrypted backup disk (erases it)",
                     "disk enroll",
                     description="Show what is on the device, then ask you to type its size and model: everything "
                     "on it is erased. It becomes LUKS2 with your passphrase (typed twice) and a key file of this "
                     "machine, then btrfs with the layout of the backups and a README. Keep the passphrase: it is "
                     "what opens the disk on a new installation.",
                     examples=(f"sudo {NAME} disk enroll /dev/sdb --name usb-red",))
    enroll.add_argument("device", help="the disk or partition to format, such as /dev/sdb")
    enroll.add_argument("--name", help="the name it is recorded by (default: disk- and the start of the LUKS UUID)")
    enroll.add_argument("--passphrase-file", metavar="FILE",
                        help="read the passphrase from this private file instead of asking (for scripts and tests)")
    adopt = command(disk, "adopt", cmd_disk_adopt, CHANGES, "make a backup disk of an earlier installation this "
                    "machine's (no formatting)", "disk adopt",
                    description="For a new installation: the disk's passphrase opens it, its backups stay, and "
                    "this machine gets a new key file in place of the lost one. You are asked to type the disk's "
                    "confirm, because a machine with the old key file can no longer open it.",
                    examples=(f"sudo {NAME} disk adopt /dev/sdb",))
    adopt.add_argument("device", help="the backup disk, as it was enrolled (such as /dev/sdb)")
    adopt.add_argument("--passphrase-file", metavar="FILE", help="read the disk's passphrase from this private file")
    command(disk, "remove", cmd_disk_remove, CHANGES, "stop using an enrolled backup disk (the disk is not touched)",
            "disk remove",
            description="This machine forgets the disk: its entry in config.json, its udev rule and its key file. "
                        "The disk and its backups stay and open with the passphrase; `disk adopt` takes it back. "
                        "You are asked to confirm.",
            examples=(f"sudo {NAME} disk remove usb-red",)).add_argument(
        "name", help="the name that `disk list` shows, or the LUKS UUID")
    command(disk, "list", cmd_disk_list, READS, "list enrolled disks", "disk list",
            description="The enrolled disks: whether each is connected, its last backup and its free space.")

    excl = group(sub, "exclude", "exclude_command", "ACTION", "exclude directories via nested subvolumes",
                 section="set up",
                 description="A snapshot does not go into a nested subvolume, so a directory made into one is left "
                 "out of every backup (caches, downloads, VM disks, game libraries).")
    e = command(excl, "add", cmd_exclude_add, CHANGES, "turn a directory into an excluded nested subvolume",
                "exclude add",
                description="Copy the directory into a new nested subvolume, verify the copy, exchange the two and "
                "record the exclusion in config.json; the old directory is removed after a second comparison. "
                "Nothing is exchanged while a program uses the directory.",
                examples=(f"sudo {NAME} exclude add ~/.cache", f"sudo {NAME} exclude add ~/VMs --nocow"))
    e.add_argument("path", help="the directory to exclude")
    e.add_argument("--nocow", action="store_true", help="files created later in it are not copy-on-write (VM disks)")
    e.add_argument("--keep-old", action="store_true",
                   help="keep the old directory (renamed) instead of removing it after verification")
    e.add_argument("--yes", action="store_true", help="answer the Steam safeguard question with yes")
    e = command(excl, "remove", cmd_exclude_remove, CHANGES, "turn an excluded subvolume back into a directory",
                "exclude remove",
                description="Copy the content into a plain directory, verify the copy, exchange the two and remove "
                            "the record from config.json; the old subvolume is removed after a second comparison. "
                            "The content is in the backups again. Nothing is exchanged while a program uses the "
                            "directory.",
                examples=(f"sudo {NAME} exclude remove ~/.cache",))
    e.add_argument("path", help="the excluded directory, as `exclude list` shows it")
    command(excl, "list", cmd_exclude_list, READS, "list exclusions", "exclude list",
            description="The excluded directories recorded in config.json.")

    conf = group(sub, "config", "config_command", "ACTION", "show and change the settings", section="set up",
                 description="The settings that no other command records: what a backup disk keeps and how often "
                 "it is looked for, and the limits of `check`. A change is applied at once.")
    command(conf, "list", cmd_config_list, VIEWS, "show the settings and their values", "config list",
            description="Every setting with its value, marked where it has its default, and what the other "
                        "commands record (the pool, the user, the disks, the exclusions).")
    cs = command(conf, "set", cmd_config_set, CHANGES, "change a setting and apply it", "config set",
                 description="Check the value, record it, then write again the btrbk configuration and the timers "
                 "it changes and reload systemd. A value that is not valid is refused and nothing is changed. "
                 "Settings: " + ", ".join(settable()) + ". "
                 "blackbox.volume is `off`, `on` or a folder: a restore copies its history (the steps done, the text "
                 "of the run, the names of the files of the system) there, to a volume that is not the system's and "
                 f"is not encrypted, so that it outlives a reinstall. `on` uses the volume labelled {blackbox.LABEL}; "
                 "nothing is formatted here. A restore reads this from the backup disk: run `send` after the change.",
                 examples=(f'sudo {NAME} config set mirror.target_keep "7d 4w"',
                           f"sudo {NAME} config set check.max_backup_age_days 14",
                           f"sudo {NAME} config set blackbox.volume on"))
    cs.add_argument("key", help="the setting, as `config list` names it")
    cs.add_argument("value", help="its new value")

    cap = command(sub, "capture", cmd_capture, CHANGES, "write the capture bundle",
                  description="Write the description of the system (packages, Flatpaks, users, subvolumes) that "
                  "goes into every snapshot. `send` and `savepoint create` run it themselves.")
    cap.add_argument("--bundle-dir", default=BUNDLE_DIR, help=argparse.SUPPRESS)  # test use
    snd = command(sub, "send", cmd_send, SEND, "mirror the current state to the connected backup disk",
                  section="back up",
                  description="Take a snapshot and mirror it to every enrolled backup disk that is connected, "
                  "together with the savepoints the disk lacks; then the disk is safe to unplug. It also runs by "
                  "itself when an enrolled disk is plugged in, and by its timer.",
                  examples=(f"sudo {NAME} send", f"sudo {NAME} send --dry-run"))
    snd.add_argument("--if-connected", action="store_true", help="no enrolled disk connected is not an error (the timer)")
    sp = group(sub, "savepoint", "savepoint_command", "ACTION", "snapshots kept until you remove them",
               section="back up",
               description="A savepoint is a snapshot taken by hand, for example before something risky. It is "
               "never removed by the retention, here or on the backup disks, and goes to every disk at its next "
               "send.")
    spc = command(sp, "create", cmd_savepoint_create, SAVEPOINT, "take a savepoint now", "savepoint create",
                  description="Take a savepoint of every configured subvolume now.",
                  examples=(f"sudo {NAME} savepoint create before-driver-update",))
    spc.add_argument("label", nargs="?", help="why, shown by `savepoint list`")
    command(sp, "list", cmd_savepoint_list, VIEWS, "list savepoints", "savepoint list",
            description="The savepoints here and on the backup disks, with their labels.")
    spr = command(sp, "remove", cmd_savepoint_remove, CHANGES,
                  "remove a savepoint here and, at its next send, on the disk", "savepoint remove",
                  resolve=resolve_remove, usage=f"{NAME} savepoint remove [-h] [--confirm NAME] [NAME]",
                  description="Delete the savepoint here at once and from each backup disk at its next send. It "
                  "shows what the removal frees and asks before it deletes. Without a name it lists the savepoints.",
                  examples=(f"sudo {NAME} savepoint remove 20261120T1200",
                            f"sudo {NAME} savepoint remove before-driver-update",
                            f"sudo {NAME} savepoint remove 20261120T1200 --confirm 20261120T1200"))
    spr.add_argument("name", metavar="NAME", nargs="*",
                     help="the savepoint: its NAME in `savepoint list`, or its label if no other savepoint has it")
    spr.add_argument("--confirm", metavar="NAME",
                     help="remove it without asking, by naming the same savepoint again (for scripts)")
    command(sub, "check", cmd_check, READS, "warn about stale backups and low space", section="inspect",
            description="Warn when the last backup of a disk is older than max_backup_age_days, or the free space "
            "on the pool or a disk is below min_free_local_gib or min_free_target_gib (the [check] table of "
            "config.json). Exits 1 when it finds something, so that its timer reports it.")
    notify = command(sub, "notify", cmd_notify, NOTIFY, None)  # hidden: started by the OnFailure= units
    notify.add_argument("--unit", required=True)
    command(sub, "status", cmd_status, READS, "show last results", section="inspect",
            description="What the last runs did, the timers, and which backup disks are connected.").add_argument(
        "--json", action="store_true", help="print it as JSON")

    command(sub, "differences", cmd_differences, READS, "show what a restore does not bring back", section="inspect",
            description="What a restore from the last backup does not bring back, and why: the rules of the program, "
            "your exclusions (`exclude add`) and the subvolumes of other programs, with their sizes as the last send "
            "measured them (spec E.23). The same list is in README.txt on the backup disk.",
            examples=(f"sudo {NAME} differences", f"sudo {NAME} differences --json")).add_argument(
        "--json", action="store_true", help="print the list as JSON, as the backup holds it (differences.json)")

    ls = command(sub, "list", cmd_list, PORTABLE, "list snapshots", section="inspect",
                 description="The snapshots with their date, subvolume, image version and kind (mirror or "
                 "savepoint), either in the local pool or, with --backup-root, on a backup disk. Runs on any Linux "
                 "with Python 3.9.",
                 examples=(f"sudo {NAME} list", f"sudo {NAME} list --backup-root /run/media/$USER/backup"))
    ls.add_argument("--backup-root", metavar="DIR", help="a backup disk opened and mounted by hand at DIR")
    ls.add_argument("--json", action="store_true", help="print it as JSON")

    restore = group(sub, "restore", "restore_command", "WHAT", "restore a path or a whole system",
                    description="Bring back one file or directory, or a whole system onto a fresh installation.")
    rp = command(restore, "path", cmd_restore_path, PORTABLE, "bring back a file or directory from a snapshot",
                 "restore path", section="restore",
                 description="Copy the path back from the newest snapshot, or the newest at or before --date. What "
                 "is there now is renamed to <name>.before-restore.<time>, never overwritten. Runs on any Linux "
                 "with Python 3.9 when the snapshot is on a disk opened by hand (--backup-root).",
                 examples=(f"sudo {NAME} restore path ~/Documents/report.odt --date 2026-11-20",
                           f"sudo {NAME} restore path ~/Photos --backup-root /mnt --to /tmp/photos"))
    rp.add_argument("path", help="the file or directory, as it is named on this system")
    rp.add_argument("--date", help="the newest snapshot at or before this time: 2026-11-14 (the end of that day), "
                                   "'2026-11-14 15:30' or 2026-11-14T15:30, local time")
    rp.add_argument("--from", dest="source", choices=("local", "target"),
                    help="the local snapshots, or those of the disk given with --backup-root")
    rp.add_argument("--to", metavar="DIR", help="copy into DIR instead of the original place")
    rp.add_argument("--backup-root", metavar="DIR", help="a backup disk opened and mounted by hand at DIR")
    rs = command(restore, "system", cmd_restore_system, RESTORE, "restore a whole system onto a fresh installation",
                 "restore system", section="restore",
                 description="On a fresh installation of the same image with a user of the same name: bring back "
                 "the operating system (image, packages, kernel arguments), home, /etc and /var from a backup "
                 "disk, then the Flatpaks; the last step, backing up the new system to the same disk, is "
                 "printed. Each phase shows its plan and asks before it changes anything; the run continues by "
                 "itself after each reboot it needs, and a run that was stopped continues where it "
                 "ended. --dry-run shows every phase.",
                 examples=(f"sudo /run/media/$USER/backup/{NAME}/{NAME} restore system "
                           "--backup-root /run/media/$USER/backup",
                           f"sudo ./{NAME} restore system --device /dev/sdb --reboot"))
    where = rs.add_mutually_exclusive_group()  # one of the two, unless --abandon (the command says so itself)
    where.add_argument("--backup-root", metavar="DIR", help="the backup disk, opened and mounted by hand at DIR")
    where.add_argument("--device", metavar="DEV", help="the backup disk (such as /dev/sdb): the tool opens and mounts it")
    rs.add_argument("--passphrase-file", metavar="FILE", help="with --device: read the passphrase from this private file")
    rs.add_argument("--reboot", action="store_true", help="reboot without asking whenever the restore needs it (after "
                    "`Apply?` this is the default; the flag stays for scripts)")
    rs.add_argument("--no-reboot", action="store_true", help="do not reboot by itself: say when to, and stop")
    rs.add_argument("--hold-terminal", action="store_true", help=argparse.SUPPRESS)  # written by the autostart entry (ADR-0130)
    rs.add_argument("--abandon", action="store_true",
                    help="end a restore that will not be continued: remove its continuation and move its record aside "
                    "(no disk, no passphrase; what was changed stays)")
    rs.add_argument("--date", help="the backup at or before this time, in the forms of `restore path --date`")
    rs.add_argument("--identity", choices=("backup", "new"),
                    help="keep the identity of the backed-up computer (it moved here), or give this one its own "
                    "(a copy, or not sure; default: by DMI)")
    rs.add_argument("--etc-take", metavar="PATH", action="append", help="take this /etc file from the backup")
    rs.add_argument("--etc-keep", metavar="PATH", action="append", help="keep this /etc file of the fresh system")
    rs.add_argument("--var-keep", metavar="DIR", action="append", help="keep this /var path of the fresh system, not the backup's")
    rs.add_argument("--flatpak-skip", metavar="APP", action="append",
                    help="do not install this system Flatpak of the backup")

    hlp = command(sub, "help", cmd_help, HELP, "show this overview, or the help of a command",
                  description="Without a command, the overview of all commands; with one, the same text as "
                  f"`{NAME} COMMAND --help`.", examples=(f"{NAME} help restore system",))
    hlp.add_argument("topic", metavar="COMMAND", nargs="*", help="a command and its subcommand, such as `disk enroll`")
    hlp.set_defaults(parser=p)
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


@contextlib.contextmanager
def ended_by_signals() -> Iterator[None]:
    """SIGHUP (a closed terminal) and SIGTERM (`kill`) end the command as an exit, with the status of a shell (129, 143),
    so that the `with` and `finally` blocks that close the backup disk and release the lock run (ADR-0127)."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return

    def end(number: int, frame: Any) -> None:
        raise SystemExit(128 + number)

    old = {n: signal.signal(n, end) for n in (signal.SIGHUP, signal.SIGTERM)}
    try:
        yield
    finally:
        for number, handler in old.items():
            signal.signal(number, handler)


def run_command(args: argparse.Namespace) -> int:
    ctx = make_context(args)
    if args.resolve is not None:  # reads only: a wrong or missing name is answered without root (E.4)
        args.resolve(ctx, args)
    args.notes = {}  # what a command adds to its end entry in the history
    if args.profile.get("history") or args.command_name == "restore path":  # PORTABLE, and it changes files
        return history.around(ctx, args.command_name, args.argv, args.notes, lambda: _run_checked(ctx, args))
    return _run_checked(ctx, args)


def _run_checked(ctx: Context, args: argparse.Namespace) -> int:
    if args.profile["preflight"]:
        require_preflight(ctx, args.profile.get("skip_checks", ()))
    if args.profile["lock"] and not args.dry_run:
        with lockmod.exclusive(lockmod.LOCK_PATH, args.command_name, args.profile.get("lock_wait", 0)):
            return args.handler(ctx, args)
    return args.handler(ctx, args)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    argv = sys.argv[1:] if argv is None else list(argv)
    if not argv:  # no command: the overview, as a usage error (section 8)
        sys.stderr.write(parser.format_help())
        return EXIT_USAGE
    args, extra = parser.parse_known_args(argv)  # usage errors exit with 2
    if extra:  # reported by the command they were typed to, with its usage (section 8)
        parser.commands.get(getattr(args, "command_name", None), parser).error(
            "unrecognized arguments: %s" % " ".join(extra))
    args.argv = argv
    if args.command in parser.groups:
        group, dest = parser.groups[args.command]
        if getattr(args, dest) is None:  # a group without an action: its help, as a usage error (section 8)
            sys.stderr.write(group.format_help())
            return EXIT_USAGE
    logging.basicConfig(format=f"{NAME}: %(message)s", level=logging.DEBUG if args.verbose else logging.INFO)
    code = _run(args)
    hold_terminal(args, code)
    return code


def _run(args: argparse.Namespace) -> int:
    try:
        with ended_by_signals():
            return run_command(args)
    except ProgramError as exc:
        print(f"{NAME}: error: %s" % exc, file=sys.stderr)
        return exc.exit_code
    except OSError as exc:
        # A file operation that no command anticipated. Commands that leave the system between two
        # states catch errors at those points themselves and say what state it is in (spec E.10).
        log.debug("unexpected error", exc_info=True)
        full = full_disk_note(str(exc), exc.filename)  # ENOSPC says so in its words
        print(f"{NAME}: error: %s%s" % (exc, full), file=sys.stderr)
        return EXIT_FAILED
    except KeyboardInterrupt:
        print(f"{NAME}: interrupted", file=sys.stderr)
        return EXIT_FAILED
