"""Text for people: one format of sizes and one way of aligning columns (ADR-0069, prior art there).

Standard library only and part of the portable group (D8, E.10), since `list` prints a table too.
"""
from __future__ import annotations

import sys

from typing import List, Sequence

UNITS = ("B", "KiB", "MiB", "GiB", "TiB", "PiB")


def warn(message: str) -> None:
    """A warning for the person: on stderr, as every message that is not the output asked for (clig.dev "Send
    messaging to stderr"; M16, ADR-0095), prefixed `warning: `; one place, so that every command says it alike."""
    print("warning: " + message, file=sys.stderr)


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
