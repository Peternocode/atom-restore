"""The command runner: the only place external commands are started (spec section 8, E.4)."""
from __future__ import annotations

import contextlib
import logging
import os
import shlex
import shutil
import subprocess
import tempfile
from typing import Any, Dict, List, NamedTuple, Optional, Sequence, Tuple

from . import NAME
from .activity import activity
from .errors import Failure
from .text import human_size

log = logging.getLogger(NAME)

NO_SPACE = "No space left on device"  # the text of ENOSPC under the fixed locale (E.4)
# What the tools say for a full disk (ADR-0129, prior art): the kernel's words, flatpak's and ostree's own floor
FULL_DISK_TEXTS = (NO_SPACE, "Not enough disk space", "min-free-space-")
FULL_DISK_HINT = ("That is a lack of space, not a fault of the command: free some and run the same command again "
                  "(a step that did not finish is repeated).")


class CommandResult(NamedTuple):
    argv: List[str]
    returncode: int
    stdout: Any  # str, or bytes when text=False
    stderr: Any


class Runner:
    """Runs external commands without a shell, logs them, honours dry-run.

    Commands that change the system must be passed with mutating=True; in dry-run
    mode they are logged and not executed. Read-only commands always run.
    """

    def __init__(self, dry_run: bool = False) -> None:
        self.dry_run = dry_run

    def run(
        self,
        argv: Sequence[str],
        *,
        mutating: bool = False,
        check: bool = True,
        input: Any = None,
        text: bool = True,
        timeout: Optional[float] = None,
        what: Optional[str] = None,
        writes: Optional[str] = None,
    ) -> CommandResult:
        """`what`: the step this command is, when its length grows with the person's data (ADR-0115); it is shown
        while the command runs. `writes`: the place the command puts data, named when the disk is full (ADR-0129)."""
        if isinstance(argv, (str, bytes)) or not all(isinstance(a, str) for a in argv):
            raise TypeError("argv must be a list of str; shell strings are not accepted")
        argv = list(argv)
        line = shlex.join(argv)
        if mutating and self.dry_run:
            log.info("dry-run, not executed: %s", line)
            empty = "" if text else b""
            return CommandResult(argv, 0, empty, empty)
        log.debug("run: %s", line)
        try:
            with activity(what) if what else contextlib.nullcontext():
                returncode, stdout, stderr = self._spawn(argv, input=input, text=text, timeout=timeout)
        except FileNotFoundError:
            raise Failure(not_found(argv[0]))
        except subprocess.TimeoutExpired:
            raise Failure("command timed out after %ss: %s" % (timeout, line))
        result = CommandResult(argv, returncode, stdout, stderr)
        if check and returncode != 0:
            raise Failure(_failed(returncode, line, stderr, writes))
        return result

    def pipe(self, first: Sequence[str], second: Sequence[str], *, mutating: bool = False,
             timeout: Optional[float] = None, writes: Optional[str] = None) -> CommandResult:
        """`first | second` without a shell (`btrfs send | btrfs receive`, spec 7.4): the exit status is the first
        that is not 0, stdout is that of `second`, stderr is both. Fails like `run` when either fails."""
        for argv in (first, second):
            if isinstance(argv, (str, bytes)) or not all(isinstance(a, str) for a in argv):
                raise TypeError("argv must be a list of str; shell strings are not accepted")
        first, second = list(first), list(second)
        line = "%s | %s" % (shlex.join(first), shlex.join(second))
        if mutating and self.dry_run:
            log.info("dry-run, not executed: %s", line)
            return CommandResult(first + ["|"] + second, 0, "", "")
        log.debug("run: %s", line)
        try:
            returncode, stdout, stderr = self._spawn_pipe(first, second, timeout=timeout)
        except FileNotFoundError as exc:
            raise Failure("command not found: %s" % (exc.filename or first[0]))
        except subprocess.TimeoutExpired:
            raise Failure("command timed out after %ss: %s" % (timeout, line))
        if returncode != 0:
            raise Failure(_failed(returncode, line, stderr, writes))
        return CommandResult(first + ["|"] + second, returncode, stdout, stderr)

    def _spawn_pipe(self, first: List[str], second: List[str], *, timeout: Optional[float]) -> Tuple[int, str, str]:
        """Start both processes connected by a pipe and wait for them. The second boundary a test double replaces
        (spec E.15); stderr of the first goes to a temporary file, so that a full pipe can never block it."""
        env = dict(os.environ, LC_ALL="C")
        with tempfile.TemporaryFile() as err1:
            p1 = subprocess.Popen(first, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=err1, env=env)
            try:
                p2 = subprocess.Popen(second, stdin=p1.stdout, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
            except BaseException:
                p1.kill()
                p1.wait()
                raise
            finally:
                p1.stdout.close()
            out2, errout2 = p2.communicate(timeout=timeout)
            rc1 = p1.wait(timeout=timeout)
            err1.seek(0)
            stderr = err1.read() + errout2
        rc = rc1 or p2.returncode
        return rc, out2.decode("utf-8", "replace"), stderr.decode("utf-8", "replace")

    def _spawn(self, argv: List[str], *, input: Any, text: bool, timeout: Optional[float]) -> Tuple[int, Any, Any]:
        """Start the process and wait for it: (exit status, stdout, stderr).

        This is the only method a test double replaces (spec E.15), so everything `run` does around it
        (the argument check, dry-run, the errors) is the same code in the tests and on the host.
        """
        kwargs: Dict[str, Any] = {
            "capture_output": True,
            "timeout": timeout,
            "env": dict(os.environ, LC_ALL="C"),
        }
        if text:
            kwargs["text"] = True
            kwargs["errors"] = "replace"
        if input is None:
            kwargs["stdin"] = subprocess.DEVNULL
        else:
            kwargs["input"] = input
        proc = subprocess.run(argv, **kwargs)
        return proc.returncode, proc.stdout, proc.stderr


def not_found(program: str) -> str:
    """Why a program could not be started. The kernel answers the same for a script whose interpreter is missing
    as for a missing program; as bash does ("bad interpreter"), the script and its interpreter are named (E.5,
    ADR-0091: btrbk is a Perl script, and the Fedora Atomic Desktops have no Perl)."""
    path = shutil.which(program) or (program if os.path.isabs(program) and os.path.exists(program) else None)
    if path:
        try:
            with open(path, "rb") as fh:
                first = fh.readline(256).decode("utf-8", "replace").strip()
        except OSError:
            first = ""
        if first.startswith("#!"):
            interpreter = (first[2:].split() or ["?"])[0]
            return "%s cannot run: its interpreter %s is not on this system (the first line of %s)" % (
                program, interpreter, path)
    return "command not found: %s" % program


def full_disk_note(output: Any, writes: Optional[str] = None) -> str:
    """The lines a failure message gets when the end of `output` says the disk is full (ADR-0129), else "": where
    it ran out, what is free there now, and what to do."""
    end = tail(output, 8)
    if not any(text in end for text in FULL_DISK_TEXTS):
        return ""
    line = "ran out of space"
    if writes:
        line += " on %s" % writes
        try:
            st = os.statvfs(writes)
            line += " (%s free now)" % human_size(st.f_bavail * st.f_frsize)
        except OSError:
            pass
    return "\n%s\n%s" % (line, FULL_DISK_HINT)


def _failed(returncode: int, line: str, stderr: Any, writes: Optional[str]) -> str:
    """The message of a failed command: its exit status and the end of its stderr, with `full_disk_note`."""
    return "command failed (exit %d): %s\n%s%s" % (returncode, line, tail(stderr), full_disk_note(stderr, writes))


def tail(data: Any, lines: int = 5) -> str:
    if isinstance(data, bytes):
        data = data.decode("utf-8", "replace")
    return "\n".join((data or "").strip().splitlines()[-lines:])
