"""The progress of a long transfer, counted beside the stream (M16, ADR-0093, E.21).

`btrfs send | btrfs receive` of tens of GB is silent: the program's own pipe in `restore system` and the one btrbk
runs in `send`. While it runs, `watch` reads once a second how many bytes each `btrfs receive` below this process has
read (`rchar` of `/proc/<pid>/io`, which follows the stream to a few KB, measured in the VM on 2026-12-01); nothing
is put into the path of the data. On a terminal one line is rewritten in place; off a terminal (the journal) there
is no progress, only the line at the end, with the size, the time and the rate.
"""
from __future__ import annotations

import os
import sys
import threading
import time
from typing import Callable, Dict, Iterator, List, Optional, TextIO

from .text import human_size

PROC = "/proc"
INTERVAL = 1.0


def _proc_text(path: str) -> str:
    try:
        with open(path, "rb") as fh:
            return fh.read().decode("utf-8", "replace")
    except OSError:
        return ""


def children(proc: str = PROC) -> Dict[int, List[int]]:
    """{parent pid: [child pids]} of every process of `proc`."""
    out: Dict[int, List[int]] = {}
    for name in os.listdir(proc) if os.path.isdir(proc) else []:
        if name.isdigit():
            parent = parse_stat_ppid(_proc_text(os.path.join(proc, name, "stat")))
            if parent is not None:
                out.setdefault(parent, []).append(int(name))
    return out


def receivers(root: int, proc: str = PROC) -> Iterator[int]:
    """The pids of `btrfs receive` among the descendants of `root`."""
    tree, todo = children(proc), [root]
    while todo:
        for pid in tree.get(todo.pop(), []):
            todo.append(pid)
            argv = _proc_text(os.path.join(proc, str(pid), "cmdline")).split("\0")
            if os.path.basename(argv[0]) == "btrfs" and "receive" in argv[1:]:
                yield pid


def parse_stat_ppid(text: str) -> Optional[int]:
    """The parent pid of a `/proc/<pid>/stat`: the second field after the name, which may hold spaces and
    parentheses (proc(5)); None for anything else."""
    fields = text.rpartition(")")[2].split()
    return int(fields[1]) if len(fields) > 1 and fields[1].isdigit() else None


def parse_io(text: str) -> Optional[int]:
    """`rchar` of a `/proc/<pid>/io`: the bytes the process has read; None when it is not there."""
    for row in text.splitlines():
        key, _, value = row.partition(":")
        if key == "rchar" and value.strip().isdigit():
            return int(value)
    return None


def received(pid: int, proc: str = PROC) -> Optional[int]:
    """What the process has read so far, None when it is gone."""
    return parse_io(_proc_text(os.path.join(proc, str(pid), "io")))


class Counter:
    """The bytes received so far by every receive seen, each counted at its highest reading (one transfer of btrbk
    may run several receives in turn)."""

    def __init__(self, root: int, proc: str = PROC) -> None:
        self.root, self.proc = root, proc
        self.seen: Dict[int, int] = {}

    def sample(self) -> int:
        for pid in receivers(self.root, self.proc):
            value = received(pid, self.proc)
            if value is not None and value > self.seen.get(pid, 0):
                self.seen[pid] = value
        return sum(self.seen.values())


def line(what: str, done: int, seconds: float, total: Optional[int] = None) -> str:
    """The progress: what, the bytes so far and the rate; with a total known before, its share and the time left
    (pv: no time left without a size). The share stays below 100 % until the end, as a total measured before is
    an estimate of the stream."""
    rate = done / seconds if seconds > 0 else 0.0
    out = "%s: %s, %s/s" % (what, human_size(done), human_size(int(rate)))
    if total:
        share = min(99, int(100 * done / total))
        left = (total - done) / rate if rate > 0 and done < total else None
        out += ", %d %% of about %s" % (share, human_size(total))
        if left is not None:
            out += ", about %s left" % duration(left)
    return out


def end_line(what: str, done: int, seconds: float) -> str:
    rate = done / seconds if seconds > 0 else 0.0
    return "%s: %s in %s (%s/s)" % (what, human_size(done), duration(seconds), human_size(int(rate)))


def duration(seconds: float) -> str:
    s = int(round(seconds))
    if s < 60:
        return "%d s" % s
    if s < 3600:
        return "%d min %02d s" % divmod(s, 60)
    return "%d h %02d min" % (s // 3600, s % 3600 // 60)


class watch:
    """`with watch("receiving home"):` around a transfer. A thread samples the receives below this process each
    `interval`; on a terminal (`stream` is a TTY) it rewrites one line, cleared at the end; in every case the end
    line goes to `out` when anything was received."""

    def __init__(self, what: str, total: Optional[int] = None, *, stream: Optional[TextIO] = None,
                 out: Optional[TextIO] = None, proc: str = PROC, root: Optional[int] = None,
                 interval: float = INTERVAL, clock: Callable[[], float] = time.monotonic) -> None:
        self.what, self.total, self.interval, self.clock = what, total, interval, clock
        self.stream = stream if stream is not None else sys.stderr
        self.out = out if out is not None else sys.stdout
        self.counter = Counter(os.getpid() if root is None else root, proc)
        self.live = _is_tty(self.stream)
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._run, name="transfer", daemon=True)
        self.started = 0.0
        self.shown = False

    def __enter__(self) -> "watch":
        self.started = self.clock()
        self.thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.stop.set()
        self.thread.join()
        done = self.counter.sample()
        if self.shown:
            self.stream.write("\r\033[K")
            self.stream.flush()
        if done and exc[0] is None:
            self.out.write(end_line(self.what, done, self.clock() - self.started) + "\n")
            self.out.flush()

    def _run(self) -> None:
        while not self.stop.wait(self.interval):
            done = self.counter.sample()
            if self.live and done:
                self.stream.write("\r\033[K  " + line(self.what, done, self.clock() - self.started, self.total))
                self.stream.flush()
                self.shown = True


def _is_tty(stream: TextIO) -> bool:
    try:
        return stream.isatty()
    except (AttributeError, ValueError):
        return False
