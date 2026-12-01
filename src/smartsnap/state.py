"""`state.json` (`STATE_PATH`): what the last runs did, per disk (spec 5.6, E.12).

Written by the commands that change the system (they hold the lock of the program, so there is one writer)
and read by `check` and `status`. A damaged file never stops a backup: it is set aside and a new one
is started.
"""
from __future__ import annotations

import json
import logging
import os
from typing import Any, Callable, Dict

from . import NAME
from . import store
from .files import atomic_write

log = logging.getLogger(NAME)

STATE_PATH = f"/var/lib/{NAME}/state.json"
STATE_FORMAT = 2  # format 1 had the field `version` (E.2, E.12, ADR-0087); it is read and written again as 2


def empty_state() -> Dict[str, Any]:
    return {"format": STATE_FORMAT, "local": {}, "targets": {}}


# The type of every key the commands read (E.12); a key that is not here is kept and never read.
_TEXT, _INT, _BOOL, _TEXTS = (str, type(None)), (int,), (bool,), "texts"
LOCAL_KEYS = {"last_success": _TEXT, "bundle": _TEXT, "warnings": _INT, "pool_used_bytes": _INT, "pool_free_bytes": _INT}
TARGET_KEYS = {"name": _TEXT, "last_attempt": _TEXT, "last_ok": _BOOL, "last_error": _TEXT, "last_success": _TEXT,
               "snapshots_sent": _INT, "snapshots_full": _INT, "snapshots_deleted": _INT, "warnings": _INT,
               "used_bytes": _INT, "free_bytes": _INT, "savepoints": _TEXTS, "savepoints_to_remove": _TEXTS}


def _fits(entry: Any, keys: Dict[str, Any]) -> bool:
    if not isinstance(entry, dict):
        return False
    for key, kind in keys.items():
        if key not in entry:
            continue
        value = entry[key]
        if kind == _TEXTS:
            if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                return False
        elif not isinstance(value, kind) or (kind == _INT and isinstance(value, bool)):
            return False
    return True


def upgraded(state: Any) -> Any:
    """A state of format 1 as format 2: the same keys, the field `format` in place of `version`."""
    if isinstance(state, dict) and "format" not in state and state.get("version") == 1:
        state = {k: v for k, v in state.items() if k != "version"}
        state["format"] = STATE_FORMAT
    return state


def check_shape(state: Any) -> bool:
    """True when the state has the shape the commands read: the version, `local` and one entry per disk, each key of
    the type it is written with (found by the property tests, M10: `check` and `status` trusted it)."""
    return isinstance(state, dict) and state.get("format") == STATE_FORMAT and _fits(state.get("local"), LOCAL_KEYS) \
        and isinstance(state.get("targets"), dict) and all(_fits(e, TARGET_KEYS) for e in state["targets"].values())


def load_state(path: str) -> Dict[str, Any]:
    """The state, or an empty one if there is none; a damaged file is moved to `<path>.damaged` first."""
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except FileNotFoundError:
        return empty_state()
    try:
        state = upgraded(json.loads(raw.decode("utf-8")))
        if not check_shape(state):
            raise ValueError("unexpected content")
        return state
    except (ValueError, UnicodeDecodeError) as exc:
        log.warning("%s is damaged (%s); keeping it as %s.damaged and starting a new one", path, exc, path)
        try:
            os.replace(path, path + ".damaged")
        except OSError:
            pass
        return empty_state()


def update_state(path: str, mutate: Callable[[Dict[str, Any]], None]) -> Dict[str, Any]:
    """Read, change by `mutate`, write atomically."""
    state = load_state(path)
    mutate(state)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    atomic_write(path, store.dumps(state), 0o644)
    return state
