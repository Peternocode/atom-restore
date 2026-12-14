"""The reboots of `restore system` and the autostart that continues it after the login (7.2, E.21)."""
from __future__ import annotations

import os
import shlex
import sys
from typing import Callable, List, Optional

from . import NAME, history
from .context import Context
from .errors import EXIT_OK
from .files import atomic_write, built_file
from .progress import RUN_LOG, Progress

BOOT_ID = "/proc/sys/kernel/random/boot_id"


def continued_line(ctx: Context, progress: Progress) -> Optional[str]:
    """The first line of a run that continues over a reboot: which phase it continues, what is left, and where the
    text of the earlier runs is (ADR-0116). Only the run that comes after the reboot and before the next phase has
    begun; a rerun inside that phase continues nothing new."""
    after = progress.state.get("reboot", {}).get("after")
    left = {"A": "phases B and C are left", "B": "phase C is left; when it ends this terminal does not open again"}
    nextphase = {"A": "B", "B": "C"}.get(after)
    if after not in left or waiting_for_reboot(ctx, progress) or any(
            step.startswith(nextphase) for step in progress.state.get("steps", {})):
        return None
    return "Continuing after the reboot of phase %s: %s. The text of the earlier runs: %s" % (
        after, left[after], os.path.join(progress.directory, RUN_LOG))


# --- reboots (A6, B9; E.21) --------------------------------------------------------------------------------------------------

def boot_id(ctx: Context) -> str:
    return (ctx.host.read_text(BOOT_ID) or "").strip()


def want_reboot(ctx: Context, progress: Progress, phase: str, ask: Callable[[str], bool]) -> int:
    """A6 or B9: record the boot, prepare the continuation, then reboot when the person says so (`--reboot` says so
    in advance, E.21); otherwise say what to run after the reboot."""
    if not ctx.runner.dry_run:
        progress.state["reboot"] = {"after": phase, "boot_id": boot_id(ctx)}
        progress.save()
        progress.copy_to_box()  # what a failure inside the boot leaves is this copy (Q41)
    for line in prepare_continuation(ctx, progress):
        print(line)
    if not ctx.runner.dry_run and not progress.state.get("no_reboot") and (progress.state.get("auto_reboot") or ask("Reboot now?")):
        print("Rebooting.")
        sys.stdout.flush()
        history.restarting(ctx, "restore system")
        progress.copy_to_box()
        ctx.runner.run(["systemctl", "reboot"], mutating=True)
        return EXIT_OK
    print("Reboot now, then run the same command again to continue:\n  %s" % progress.state.get("command", ""))
    return EXIT_OK


# --- the continuation over a reboot (E.21) ----------------------------------------------------------------------------

AUTOSTART = f"/etc/xdg/autostart/{NAME}-restore.desktop"
# The first one present opens the continuation, with how it is told to run a command: the launcher of the desktop's
# default terminal when the system has it (it asks the system, E.10), else the terminals of the image flavours
TERMINALS = (("/usr/bin/xdg-terminal-exec", ["--"]), ("/usr/bin/konsole", ["-e"]), ("/usr/bin/ptyxis", ["--"]),
             ("/usr/bin/gnome-terminal", ["--"]))


def continuation_command(progress: Progress) -> Optional[List[str]]:
    device = progress.state.get("continue_device")
    if not device:
        return None
    return (["sudo", os.path.join(progress.directory, NAME), "restore", "system", "--device", device]
            + (["--reboot"] if progress.state.get("auto_reboot") else [])
            + (["--no-reboot"] if progress.state.get("no_reboot") else []) + ["--hold-terminal"])


def prepare_continuation(ctx: Context, progress: Progress) -> List[str]:
    """Copy the tool to the pool and write the autostart entry that runs it after the next login. Returns what to
    tell the person."""
    command = continuation_command(progress)
    tool = built_file(sys.argv[0] if sys.argv else "")
    if command is None:
        return ["The backup disk is not a LUKS disk, so the restore does not continue by itself after the reboot."]
    if tool is None:
        return [f"This run is not from the built {NAME} file, so the restore does not continue by itself after the "
                "reboot."]
    terminal = next(((path, flag) for path, flag in TERMINALS if ctx.host.exists(path)), None)
    if ctx.runner.dry_run:
        return []
    copy = ctx.host.path(command[1])
    if os.path.realpath(tool) != os.path.realpath(copy):
        with open(tool, "rb") as fh:
            atomic_write(copy, fh.read(), 0o700)
    if terminal is None:
        return ["No terminal program was found to open after the reboot; then run: %s" % shlex.join(command)]
    entry = (f"[Desktop Entry]\nType=Application\nName=Continue the {NAME} restore\nNoDisplay=true\n"
             "Exec=%s\n" % shlex.join([os.path.basename(terminal[0])] + terminal[1] + command))
    os.makedirs(ctx.host.path(os.path.dirname(AUTOSTART)), exist_ok=True)
    atomic_write(ctx.host.path(AUTOSTART), entry.encode(), 0o644)
    return ["After the reboot and the login a terminal opens with: %s" % shlex.join(command)]


def remove_continuation(ctx: Context, progress: Progress) -> None:
    """The restore is finished: the autostart entry and the copy of the tool go (E.21)."""
    if ctx.runner.dry_run:
        return
    for path in (AUTOSTART, os.path.join(progress.directory, NAME)):
        if ctx.host.exists(path):
            os.remove(ctx.host.path(path))


def waiting_for_reboot(ctx: Context, progress: Progress) -> Optional[str]:
    """The phase whose reboot has not happened yet, or None."""
    reboot = progress.state.get("reboot")
    if reboot and reboot.get("boot_id") == boot_id(ctx):
        return reboot.get("after")
    return None
