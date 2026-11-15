"""Writing files so that a crash or a concurrent reader never sees a half-written one."""
from __future__ import annotations

import os
from typing import Optional


def fsync_dir(path: str) -> None:
    """Make renames and new entries in directory `path` durable."""
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _write_and_sync(fd: int, data: bytes) -> None:
    """Write `data` to the open descriptor, close it, and have it on disk."""
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())


def write_new(path: str, data: bytes, mode: int = 0o600) -> None:
    """Create `path`, which must not exist, with `data`; the file is synced, its directory is not (the caller
    syncs it once after many files)."""
    _write_and_sync(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode), data)


def atomic_write(path: str, data: bytes, mode: Optional[int] = None) -> None:
    """Replace `path` with `data`: write a temporary file next to it, fsync, rename, fsync the directory.

    `mode` defaults to the mode of the existing file, else 0644. Owner and group are those of the
    writing process (root for every command that edits system files).
    """
    if mode is None:
        try:
            mode = os.stat(path).st_mode & 0o7777
        except FileNotFoundError:
            mode = 0o644
    directory = os.path.dirname(os.path.abspath(path))
    tmp = os.path.join(directory, ".%s.smartsnap-tmp" % os.path.basename(path))
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, mode)
    try:
        _write_and_sync(fd, data)
        os.chmod(tmp, mode)  # O_CREAT applies the umask
        os.rename(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    fsync_dir(directory)
