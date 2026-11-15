"""`/var/lib/smartsnap/state.json`: what the last runs did, per disk (spec 5.6, E.12).

Written by the commands that change the system (they hold the smartsnap lock, so there is one writer)
and read by `check` and `status`. A damaged file never stops a backup: it is set aside and a new one
is started.
"""
from __future__ import annotations

import json
import logging
import os
from typing import Any, Callable, Dict

from .files import atomic_write

log = logging.getLogger("smartsnap")

STATE_PATH = "/var/lib/smartsnap/state.json"
STATE_VERSION = 1


def empty_state() -> Dict[str, Any]:
    return {"version": STATE_VERSION, "local": {}, "targets": {}}


def load_state(path: str) -> Dict[str, Any]:
    """The state, or an empty one if there is none; a damaged file is moved to `<path>.damaged` first."""
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except FileNotFoundError:
        return empty_state()
    try:
        state = json.loads(raw.decode("utf-8"))
        if not isinstance(state, dict) or state.get("version") != STATE_VERSION \
                or not isinstance(state.get("local"), dict) or not isinstance(state.get("targets"), dict):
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
    atomic_write(path, (json.dumps(state, indent=2, sort_keys=True) + "\n").encode("utf-8"), 0o644)
    return state
