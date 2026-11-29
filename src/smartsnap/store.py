"""The program's own files as JSON (spec 4.3 "Formats", ADR-0079, E.10): the one way they are serialized.

Indented by two, keys sorted, text outside ASCII escaped (a name that is not valid UTF-8 still makes valid JSON), a
newline at the end, and no NaN or infinity (`json` writes them by default, and no other reader of JSON takes them).
A format frozen on the backup disk keeps its bytes until its next number (4.3). The output of `--json` is not a file
of the program and is printed by its command.
"""
from __future__ import annotations

import json
from typing import Any


def dumps(data: Any) -> bytes:
    """The bytes of one file of the program."""
    return (json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n").encode("ascii")
