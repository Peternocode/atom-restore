"""One command of the program that changes the system at a time (spec E.10, E.12).

btrbk has its own lock, which covers only btrbk. This one keeps, for example, the scheduled `send`
from writing the capture bundle while a manual `capture` writes it, or from snapshotting `home` in the
middle of an `exclude add`. It is an flock on a file in /run: released by the kernel when the process
ends, however it ends, so a crash leaves no stale lock. Child processes do not inherit it (the runner
starts them with close_fds).
"""
from __future__ import annotations

import contextlib
import fcntl
import os
import re
import sys
import time
from typing import Callable, Iterator, Optional, TextIO

from . import NAME
from .errors import PreconditionError
from .text import duration

REPEAT_EVERY = 300  # seconds between two lines "still waiting", as the restore waits for the system (ADR-0112)

LOCK_PATH = f"/run/lock/{NAME}.lock"


def stopped_hint(holder: str, proc: str = "/proc") -> str:
    """What to do when the holder ("pid N: command") is a stopped process, which never finishes by itself
    (ADR-0144); empty otherwise, or when that cannot be told."""
    found = re.match(r"pid (\d+):", holder)
    if not found:
        return ""
    try:
        with open("%s/%s/stat" % (proc, found.group(1)), encoding="utf-8", errors="replace") as fh:
            state = fh.read().rsplit(")", 1)[-1].split()[0]
    except (OSError, IndexError):
        return ""
    return "; it is stopped (Ctrl+Z) and will not finish by itself: type `fg` in its terminal" if state == "T" else ""


@contextlib.contextmanager
def exclusive(path: str, what: str, wait: float = 0.0, _sleep: Callable[[float], None] = time.sleep,
              _clock: Callable[[], float] = time.monotonic, _err: Optional[TextIO] = None) -> Iterator[None]:
    """Hold the lock for the duration. If another command holds it: with `wait` = 0 say which one and do not
    wait; with `wait` seconds, retry every 2 seconds until the time is up (the scheduled snapshot waits for a
    running `exclude add` rather than failing and sending a notification about something expected). A wait is
    said on stderr at once, with the holder and the limit, and again every `REPEAT_EVERY` (ADR-0115: found on the
    host, 2026-12-08, a `send` waiting silently for the one udev had started looked hung)."""
    err = _err if _err is not None else sys.stderr
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o644)
    try:
        deadline, said = _clock() + wait, None
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                holder = os.pread(fd, 200, 0).decode("utf-8", "replace").strip() or "unknown"
                now = _clock()
                if wait and now < deadline and (said is None or now - said >= REPEAT_EVERY):
                    err.write(f"another {NAME} command is running (%s): %s, for up to %s more\n"
                              % (holder, "waiting for it to finish" if said is None else "still waiting",
                                 duration(deadline - now)))
                    err.flush()
                    said = now
                if now >= deadline:
                    raise PreconditionError(f"another {NAME} command is running (%s)%s; try again when it has "
                                            "finished%s" % (holder, " and did not finish within %d s" % wait if wait
                                                            else "", stopped_hint(holder)))
                _sleep(min(2.0, max(0.0, deadline - _clock())))
        os.ftruncate(fd, 0)
        os.pwrite(fd, ("pid %d: %s\n" % (os.getpid(), what)).encode(), 0)
        yield
    finally:
        os.close(fd)  # releases the lock
