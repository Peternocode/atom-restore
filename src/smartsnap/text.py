"""Text for people: one format of sizes and one way of aligning columns (ADR-0069, prior art there), and the only
formats of a time the program writes (ADR-0086).

Standard library only and part of the portable group (D8, E.10), since `list` prints a table too.
"""
from __future__ import annotations

import datetime
import sys

from typing import List, Optional, Sequence

UNITS = ("B", "KiB", "MiB", "GiB", "TiB", "PiB")
STORED = "%Y-%m-%dT%H:%M:%SZ"


def stored_time(now: datetime.datetime) -> str:
    """The time as the program stores it: UTC, marked `Z`."""
    return now.astimezone(datetime.timezone.utc).strftime(STORED)


def parse_stored_time(stamp: Optional[str]) -> Optional[datetime.datetime]:
    try:
        return datetime.datetime.strptime(stamp or "", STORED).replace(tzinfo=datetime.timezone.utc)
    except ValueError:
        return None


def aside_stamp(now: datetime.datetime) -> str:
    """The time in the name of what is put aside (D7): the person's clock, with its offset (ADR-0086)."""
    return now.astimezone().strftime("%Y%m%dT%H%M%S%z")


def shown_time(taken: datetime.datetime) -> str:
    """A time as a person reads it, in the clock it carries."""
    return taken.strftime("%Y-%m-%d %H:%M")


def listed_time(taken: datetime.datetime) -> str:
    """The `date` of a snapshot in the `--json` output (E.17)."""
    return taken.strftime("%Y-%m-%dT%H:%M")


def shown_day(taken: datetime.datetime) -> str:
    return taken.strftime("%Y-%m-%d")


def warn(message: str) -> None:
    """A warning for the person: on stderr, as every message that is not the output asked for (clig.dev "Send
    messaging to stderr"; M16, ADR-0095), prefixed `warning: `; one place, so that every command says it alike."""
    print("warning: " + message, file=sys.stderr)


def duration(seconds: float) -> str:
    """How long a step took or has run, for people: seconds, then minutes, then hours."""
    s = int(round(seconds))
    if s < 60:
        return "%d s" % s
    if s < 3600:
        return "%d min %02d s" % divmod(s, 60)
    return "%d h %02d min" % (s // 3600, s % 3600 // 60)


def human_size(n: int) -> str:
    """A size as people read it (ADR-0069): powers of 1024 named by IEC (`KiB`, `MiB`, `GiB`), the largest unit in
    which the value is at least 1; one decimal below 10 and none from 10 on, as `du -h` and `df -h`; rounded to the
    nearest, so a free space shown is never more than half a step above the real one."""
    value, unit = float(n), 0
    while unit < len(UNITS) - 1 and round(value, 1) >= 1024:
        value, unit = value / 1024, unit + 1
    if unit == 0:
        return "%d B" % n
    text = "%.1f" % value if round(value, 1) < 10 else "%.0f" % value
    return "%s %s" % (text, UNITS[unit])


def columns(rows: Sequence[Sequence[str]], indent: str = "", right: Sequence[int] = ()) -> List[str]:
    """Rows aligned in columns by the width of their content, two spaces apart, as `column -t` and the transaction
    table of dnf (ADR-0069); the columns in `right` (sizes, counts) aligned to the right; the last one not padded."""
    if not rows:
        return []
    count = max(len(r) for r in rows)
    widths = [max(len(r[i]) if i < len(r) else 0 for r in rows) for i in range(count)]
    out = []
    for r in rows:
        cells = []
        for i, cell in enumerate(r):
            if i in right:
                cells.append(cell.rjust(widths[i]))
            elif i < len(r) - 1:
                cells.append(cell.ljust(widths[i]))
            else:
                cells.append(cell)
        out.append((indent + "  ".join(cells)).rstrip())
    return out
