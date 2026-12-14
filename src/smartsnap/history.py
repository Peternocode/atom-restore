"""The history of the commands that change something (ADR-0146): each writes a start and an end entry to the system
journal with `logger --journald`; after each entry the black box, and at its next run `send`, append the new ones, as
`journalctl -o json` gives them, to a JSON Lines file (ADR-0147)."""
from __future__ import annotations

import hashlib
import json
import os
import shlex
from typing import Any, Callable, Dict, Optional, Sequence, Set

from . import NAME, version
from .blackbox import FOLDER, OFF, ON, labelled, open_box
from .context import Context
from .errors import EXIT_FAILED, ProgramError
from .text import warn

IDENTIFIER = NAME + "-history"  # apart from the program's own output, which `notify` reads under NAME
FILE_NAME = "history.jsonl"
# what is kept of a journal entry; journalctl adds the cursor, the two times and the boot by itself (ADR-0152)
KEPT = ("MESSAGE", "PRIORITY") + tuple("ATOM_RESTORE_" + key for key in
                                       ("COMMAND", "PHASE", "BUILD", "ARGS", "EXIT", "ERROR", "OLD", "NEW", "BACKUP"))


def message_id(command: str) -> str:
    """The MESSAGE_ID of a command: 128 bits as hex, the same on every system (man systemd.journal-fields)."""
    return hashlib.sha256((IDENTIFIER + " " + command).encode("utf-8")).hexdigest()[:32]


def _write(ctx: Context, command: str, phase: str, priority: int, fields: Dict[str, Any]) -> None:
    """One entry. A failure is said and stops nothing: the history is never a reason to fail a command."""
    entry = dict({"MESSAGE": "%s: %s %s" % (NAME, command, phase), "SYSLOG_IDENTIFIER": IDENTIFIER,
                  "MESSAGE_ID": message_id(command), "PRIORITY": priority,
                  "ATOM_RESTORE_COMMAND": command, "ATOM_RESTORE_PHASE": phase, "ATOM_RESTORE_BUILD": version()},
                 **{"ATOM_RESTORE_" + key: value for key, value in fields.items()})
    text = "".join("%s=%s\n" % (key, " ".join(str(value).splitlines())) for key, value in entry.items())
    try:
        ctx.runner.run(["logger", "--journald"], input=text, mutating=True)
    except ProgramError as exc:
        warn("this command is not in the history (%s)" % exc)
        return
    _to_box(ctx)


def restarting(ctx: Context, command: str) -> None:
    """The entry before a command restarts the computer: its end entry may not reach the disk (ADR-0152)."""
    if not ctx.runner.dry_run and ctx.euid == 0:
        _write(ctx, command, "reboot", 6, {})


def _to_box(ctx: Context) -> None:
    """Bring the history in the black box up to now, if one is set and is there (ADR-0147). A volume that is not
    connected is not said: the next entry after it is back brings everything it lacks."""
    if ctx.cfg is None or ctx.cfg.blackbox.volume == OFF:  # `restore system` has no configuration until it reads one
        return
    setting = ctx.cfg.blackbox.volume
    try:
        if setting == ON and not labelled(ctx):
            return
        box = open_box(ctx, setting, ctx.cfg.pool)
        if box is None:
            return
        try:
            folder = os.path.join(ctx.host.path(box.root), FOLDER)
            os.makedirs(folder, mode=0o700, exist_ok=True)
            export(ctx, os.path.join(folder, FILE_NAME))
            ctx.runner.run(["sync"], mutating=True)
        finally:
            box.close()
    except (ProgramError, OSError) as exc:
        warn("the history of commands is not in the black box (%s)" % exc)


def around(ctx: Context, command: str, argv: Sequence[str], notes: Dict[str, Any], body: Callable[[], int]) -> int:
    """Run `body` between the two entries of the history. `notes`: what the command adds to the end entry while it
    runs. Nothing is written in a dry run, or without root (such an entry is not exported)."""
    if ctx.runner.dry_run or ctx.euid != 0:
        return body()
    _write(ctx, command, "start", 6, {"ARGS": shlex.join(argv)})
    code, error = EXIT_FAILED, ""
    try:
        code = body()
        return code
    except ProgramError as exc:
        code, error = exc.exit_code, str(exc)
        raise
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else EXIT_FAILED
        raise
    except BaseException as exc:
        error = "%s: %s" % (type(exc).__name__, exc)
        raise
    finally:
        more = dict(notes, EXIT=code, **({"ERROR": error} if error else {}))
        _write(ctx, command, "end", 3 if error else (4 if code else 6), more)


def _cursor(line: bytes) -> Optional[str]:
    try:
        found = json.loads(line)["__CURSOR"]
    except (ValueError, KeyError, TypeError, RecursionError):
        return None
    return found if isinstance(found, str) else None


def export(ctx: Context, path: str) -> None:
    """Append to the file at `path` (a real path) the entries of the history that it lacks. Its lines are only ever
    added to, so a system restored from an older backup cannot make the history shorter. A line cut by an
    interrupted write is dropped."""
    if ctx.runner.dry_run or ctx.euid != 0:
        return
    ctx.runner.run(["journalctl", "--sync"])  # the entry just written is read back only after this
    with open(path, "a+b") as fh:
        fh.seek(0)
        data = fh.read()
        whole = data[:data.rfind(b"\n") + 1]
        have: Set[str] = set()
        last = None
        for line in whole.splitlines():
            last = _cursor(line) or last
            have.add(last or "")
        argv = ["journalctl", "-q", "--no-pager", "-o", "json", "--all", "--output-fields=" + ",".join(KEPT),
                "SYSLOG_IDENTIFIER=" + IDENTIFIER, "_UID=0"]
        found = ctx.runner.run(argv + (["--after-cursor=" + last] if last else [])).stdout
        # a cursor the journal does not have (a new system) is looked up by time, which may repeat entries
        new = [line for line in found.encode("utf-8").splitlines() if _cursor(line) not in have | {None}]
        if len(whole) != len(data):
            fh.truncate(len(whole))
        fh.write(b"".join(line + b"\n" for line in new))
        fh.flush()
        os.fsync(fh.fileno())
