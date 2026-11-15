"""One smartsnap command that changes the system at a time (spec E.10).

btrbk has its own lock, which covers only btrbk. This one keeps, for example, the hourly `snapshot`
from writing the capture bundle while a manual `capture` writes it, or from snapshotting `home` in the
middle of an `exclude add`. It is an flock on a file in /run: released by the kernel when the process
ends, however it ends, so a crash leaves no stale lock. Child processes do not inherit it (the runner
starts them with close_fds).
"""
from __future__ import annotations

import contextlib
import fcntl
import os
from typing import Iterator

from .errors import PreconditionError

LOCK_PATH = "/run/lock/smartsnap.lock"


@contextlib.contextmanager
def exclusive(path: str, what: str) -> Iterator[None]:
    """Hold the lock for the duration; if another command holds it, say which one and do not wait."""
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o644)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            holder = os.pread(fd, 200, 0).decode("utf-8", "replace").strip() or "unknown"
            raise PreconditionError("another smartsnap command is running (%s); try again when it has finished" % holder)
        os.ftruncate(fd, 0)
        os.pwrite(fd, ("pid %d: %s\n" % (os.getpid(), what)).encode(), 0)
        yield
    finally:
        os.close(fd)  # releases the lock
