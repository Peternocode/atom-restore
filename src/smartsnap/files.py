"""Writing files so that a crash or a concurrent reader never sees a half-written one, and the one file the program
is delivered as."""
from __future__ import annotations

import os
import zipfile
from typing import Optional

from . import NAME


def built_file(argv0: str) -> Optional[str]:
    """The built single file (a zipapp, E.10) this run was started from, named by `argv0`, or None when it runs from
    the sources: the file `install` copies, `send` puts on the disk and a restore leaves to continue after the
    reboot. The one answer to that question (ADR-0092 found two)."""
    path = os.path.realpath(argv0) if argv0 else ""
    return path if path and os.path.isfile(path) and zipfile.is_zipfile(path) else None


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


def publish(part: str, path: str) -> None:
    """Put the finished file `part`, written by another program, in place of `path`, as durably as
    `atomic_write` does."""
    fd = os.open(part, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(part, path)
    fsync_dir(os.path.dirname(os.path.abspath(path)))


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
    tmp = os.path.join(directory, f".%s.{NAME}-tmp" % os.path.basename(path))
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
