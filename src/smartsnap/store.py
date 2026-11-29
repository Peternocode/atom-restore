"""The program's own files as JSON (spec 4.3 "Formats", ADR-0079, E.10): the one way they are serialized.

Indented by two, keys sorted, a newline at the end, and no NaN or infinity (`json` writes them by default, and no
other reader of JSON takes them). A format frozen on the backup disk keeps its bytes until its next number (4.3):
its writer passes the options it was frozen with (`savepoints.json` of format 1). The output of `--json` is not a
file of the program and is printed by its command.
"""
from __future__ import annotations

import json
from typing import Any


def dumps(data: Any, *, sort_keys: bool = True, ensure_ascii: bool = True) -> bytes:
    """The bytes of one file of the program."""
    return (json.dumps(data, indent=2, sort_keys=sort_keys, ensure_ascii=ensure_ascii, allow_nan=False)
            + "\n").encode("utf-8")
