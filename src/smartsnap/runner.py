"""The command runner: the only place external commands are started (spec section 8, E.4)."""
from __future__ import annotations

import logging
import os
import shlex
import subprocess
from typing import Any, Dict, List, NamedTuple, Optional, Sequence, Tuple

from .errors import Failure

log = logging.getLogger("smartsnap")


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
    ) -> CommandResult:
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
            returncode, stdout, stderr = self._spawn(argv, input=input, text=text, timeout=timeout)
        except FileNotFoundError:
            raise Failure("command not found: %s" % argv[0])
        except subprocess.TimeoutExpired:
            raise Failure("command timed out after %ss: %s" % (timeout, line))
        result = CommandResult(argv, returncode, stdout, stderr)
        if check and returncode != 0:
            raise Failure("command failed (exit %d): %s\n%s" % (returncode, line, tail(stderr)))
        return result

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


def tail(data: Any, lines: int = 5) -> str:
    if isinstance(data, bytes):
        data = data.decode("utf-8", "replace")
    return "\n".join((data or "").strip().splitlines()[-lines:])
