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
import time
from typing import Callable, Iterator

from . import NAME
from .errors import PreconditionError

LOCK_PATH = f"/run/lock/{NAME}.lock"


@contextlib.contextmanager
def exclusive(path: str, what: str, wait: float = 0.0, _sleep: Callable[[float], None] = time.sleep,
              _clock: Callable[[], float] = time.monotonic) -> Iterator[None]:
    """Hold the lock for the duration. If another command holds it: with `wait` = 0 say which one and do not
    wait; with `wait` seconds, retry every 2 seconds until the time is up (the scheduled snapshot waits for a
    running `exclude add` rather than failing and sending a notification about something expected)."""
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o644)
    try:
        deadline = _clock() + wait
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if _clock() >= deadline:
                    holder = os.pread(fd, 200, 0).decode("utf-8", "replace").strip() or "unknown"
                    raise PreconditionError(f"another {NAME} command is running (%s)%s; try again when it has "
                                            "finished" % (holder, " and did not finish within %d s" % wait if wait else ""))
                _sleep(min(2.0, max(0.0, deadline - _clock())))
        os.ftruncate(fd, 0)
        os.pwrite(fd, ("pid %d: %s\n" % (os.getpid(), what)).encode(), 0)
        yield
    finally:
        os.close(fd)  # releases the lock
