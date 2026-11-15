"""Talking to the person at the terminal."""
from __future__ import annotations

import sys


def confirm(question: str, assume_yes: bool = False) -> bool:
    """Ask on the terminal. Without a terminal and without --yes the answer is no: nothing is assumed."""
    if assume_yes:
        return True
    if not sys.stdin or not sys.stdin.isatty():
        return False
    print("%s [y/N] " % question, end="", flush=True)
    return sys.stdin.readline().strip().lower() in ("y", "yes")


def human_size(n: int) -> str:
    gib = n / float(1 << 30)
    return "%.1f TiB" % (gib / 1024) if gib >= 1024 else "%.1f GiB" % gib
