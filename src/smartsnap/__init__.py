"""The program: backup and restore of the working state of Bazzite, with btrbk as its engine (spec 1). See spec/README.md.

Standard library only, Python 3.9 (spec D8, E.3). Module map and dependency rules: spec appendix E.10.
"""
import json
import os
from typing import Optional

# The name of the program, written here only (E.10, ADR-0096): every name shown to a person or written on a system
# or a disk is built from it.
NAME = "atom-restore"
__version__ = "0.1.0-m2"
BUILD_FILE = "build.json"  # written into the built file by tools/build.py (ADR-0143); the sources have none


def build_label(data: Optional[bytes]) -> str:
    """Which build the bytes of `BUILD_FILE` name, for a person; `data` None: no such file."""
    try:
        found = json.loads(data or b"")
        return "%s%s, %s" % (found["commit"], "+changes" if found["changes"] else "", found["date"])
    except (ValueError, KeyError, TypeError, RecursionError):
        return "build unknown"


def version() -> str:
    """The version and the build of the running program."""
    try:
        data = __loader__.get_data(os.path.join(os.path.dirname(__file__), BUILD_FILE))
    except OSError:
        data = None
    return "%s (%s)" % (__version__, build_label(data))
