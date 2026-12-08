"""What a step shows while it runs, when its length grows with the person's data (spec 8, ADR-0115).

`with activity("comparing the backup with this system", "entries") as act:` around such a step, and `act.add()` for
each thing it has done when it can count. On a terminal (stderr is a TTY), once the step has run `DELAY`, one line
on stderr is rewritten every `INTERVAL`: what, the count so far, the time; it is cleared at the end. On a terminal
or not, a step that ran `DELAY` or longer ends with one line on stdout, which the journal keeps; a quicker step, or
one that failed, shows nothing of this (git's delayed progress, restic's summary). No share and no time left: the
total is not known before (pv). The transfers of `btrfs receive` have their own line, with bytes and rate
(`transfer`, ADR-0093).
"""
from __future__ import annotations

import sys
import threading
import time
from typing import Callable, Optional, TextIO

from .text import duration

DELAY = 1.0      # Nielsen: after a second a person notices the wait
INTERVAL = 1.0


def line(what: str, count: int, unit: Optional[str], seconds: float) -> str:
    """The line while the step runs."""
    done = "%d %s, " % (count, unit) if unit else ""
    return "%s: %s%s" % (what, done, duration(seconds))


def end_line(what: str, count: int, unit: Optional[str], seconds: float) -> str:
    """The line at the end of a step that took `DELAY` or longer."""
    done = "%d %s in " % (count, unit) if unit else ""
    return "%s: %s%s" % (what, done, duration(seconds))


class activity:
    """A step of the person's data; `add(n)` counts `unit` (None: the step shows only its time)."""

    def __init__(self, what: str, unit: Optional[str] = None, *, stream: Optional[TextIO] = None,
                 out: Optional[TextIO] = None, clock: Callable[[], float] = time.monotonic,
                 delay: float = DELAY, interval: float = INTERVAL) -> None:
        self.what, self.unit, self.clock, self.delay, self.interval = what, unit, clock, delay, interval
        self.stream = stream if stream is not None else sys.stderr
        self.out = out if out is not None else sys.stdout
        self.count = 0
        self.started = 0.0
        self.shown = False
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._run, name="activity", daemon=True)

    def add(self, n: int = 1) -> None:
        self.count += n

    def __enter__(self) -> "activity":
        self.started = self.clock()
        if _is_tty(self.stream):
            self.thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.stop.set()
        if self.thread.is_alive():
            self.thread.join()
        if self.shown:
            self.stream.write("\r\033[K")
            self.stream.flush()
        seconds = self.clock() - self.started
        if exc[0] is None and seconds >= self.delay:
            self.out.write(end_line(self.what, self.count, self.unit, seconds) + "\n")
            self.out.flush()

    def _run(self) -> None:
        if self.stop.wait(self.delay):
            return
        while True:
            self.stream.write("\r\033[K  " + line(self.what, self.count, self.unit, self.clock() - self.started))
            self.stream.flush()
            self.shown = True
            if self.stop.wait(self.interval):
                return


def _is_tty(stream: TextIO) -> bool:
    try:
        return stream.isatty()
    except (AttributeError, ValueError):
        return False
