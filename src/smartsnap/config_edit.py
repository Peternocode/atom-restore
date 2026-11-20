"""Edits of config.toml (spec E.10): the file belongs to the person, so smartsnap only appends and inserts, never
rewrites what is there, and every edit is checked and written atomically. What the file means is `config`."""
from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from .config import Config, config_from_dict, load_config
from .errors import Failure
from .files import atomic_write

# Every edit checks that the result still loads, then replaces the file atomically (a timer reading it at the
# same moment sees the old or the new file).

NEW_CONFIG_HEADER = ("# smartsnap configuration. `smartsnap install` adds the keys that are missing here\n"
                     "# and changes nothing else.\n")


def parse_toml(text: str, where: str) -> Config:
    """The configuration in `text`; text that does not parse or validate is a Failure that names `where`."""
    try:
        import tomllib  # Python 3.11+
    except ImportError:
        raise Failure("editing %s needs Python 3.11 or newer (tomllib)" % where)
    try:
        return config_from_dict(tomllib.loads(text))
    except tomllib.TOMLDecodeError as exc:
        raise Failure("%s: %s" % (where, exc))


def edit_config(config_path: str, append: str) -> None:
    """Append TOML text to config.toml (created if missing) after checking that the result is valid."""
    try:
        with open(config_path, "r", encoding="utf-8") as fh:
            text = fh.read()
    except FileNotFoundError:
        text = NEW_CONFIG_HEADER
    except OSError as exc:
        raise Failure("cannot read %s: %s" % (config_path, exc))
    if text and not text.endswith("\n"):
        text += "\n"
    new_text = text + "\n" + append
    parse_toml(new_text, "%s after the edit" % config_path)
    try:
        os.makedirs(os.path.dirname(config_path), exist_ok=True)
        atomic_write(config_path, new_text.encode("utf-8"))
    except OSError as exc:
        raise Failure("cannot write %s: %s" % (config_path, exc))


def append_exclude_to_config(config_path: str, path: str, nocow: bool) -> bool:
    """Record the exclusion in config.toml; False if it is already there."""
    if any(e.path == path for e in load_config(config_path).excludes):
        return False
    edit_config(config_path, "[[exclude]]\npath = %s\nnocow = %s\n" % (json.dumps(path), "true" if nocow else "false"))
    return True


# Missing keys, added by `install`. Top-level keys must precede every table header in TOML (a key written
# after `[[exclude]]` would belong to that table), so they are inserted before the first table; existing
# text, comments and tables are not touched.

NEW_CONFIG_TEMPLATE = (
    "\n# What the disk keeps and the checks have defaults. To change one, uncomment it:\n"
    "# [mirror]\n# target_keep = \"1d\"      # besides the newest: the first backup of today and yesterday; \"latest\": newest only\n"
    "# send_every  = \"daily\"   # how often a disk that stays plugged in is backed up\n"
    "# [check]\n# max_backup_age_days = 7\n# min_free_local_gib  = 30\n# min_free_target_gib = 30\n")

_TABLE_HEADER_RE = re.compile(r"^\s*\[")


def toml_value(value: Any) -> str:
    """TOML text of a string, a bool, an int or a list of those (a JSON string is a valid TOML string)."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        return json.dumps(value)
    if isinstance(value, list):
        return "[" + ", ".join(toml_value(v) for v in value) + "]"
    raise TypeError("no TOML form for %r" % (value,))


def insert_top_level_keys(text: str, additions: Dict[str, Any]) -> str:
    """`key = value` lines for `additions`, placed before the first table header (or at the end)."""
    block = "".join("%s = %s\n" % (k, toml_value(v)) for k, v in additions.items())
    lines = text.splitlines(keepends=True)
    for i, line in enumerate(lines):
        if _TABLE_HEADER_RE.match(line):
            return "".join(lines[:i]) + block + "\n" + "".join(lines[i:])
    if text and not text.endswith("\n"):
        text += "\n"
    return text + block


def plan_missing_keys(text: Optional[str], wanted: Dict[str, Any], where: str) -> Tuple[Optional[str], List[str]]:
    """The text of config.toml with the keys of `wanted` that it lacks, and which keys were added.

    `text` None means the file does not exist: a new one is written, with the template of the optional
    tables. Returns (None, []) when nothing is missing. The result is checked before it is returned: it must
    parse, every old key must keep its value, every added key must be top-level with the intended value, and
    the whole must pass the validation of the configuration. A line that only looks like a table header
    (inside a multi-line string, say) would make one of those checks fail, and the edit is refused.
    """
    try:
        import tomllib  # Python 3.11+
    except ImportError:
        raise Failure("editing %s needs Python 3.11 or newer (tomllib)" % where)
    try:
        old = tomllib.loads(text) if text is not None else {}
    except tomllib.TOMLDecodeError as exc:
        raise Failure("%s: %s" % (where, exc))
    missing = {k: v for k, v in wanted.items() if k not in old}
    if not missing:
        return None, []
    if text is None:
        new_text = NEW_CONFIG_HEADER + "\n" + "".join("%s = %s\n" % (k, toml_value(v)) for k, v in missing.items()) \
            + NEW_CONFIG_TEMPLATE
    else:
        new_text = insert_top_level_keys(text, missing)
    try:
        new = tomllib.loads(new_text)
    except tomllib.TOMLDecodeError as exc:
        raise Failure("%s: the edit would make the file invalid (%s); nothing was changed" % (where, exc))
    for k, v in old.items():
        if new.get(k) != v:
            raise Failure("%s: the edit would change the value of %r; nothing was changed" % (where, k))
    for k, v in missing.items():
        if new.get(k) != v:
            raise Failure("%s: the key %r did not end up at the top level; nothing was changed" % (where, k))
    config_from_dict(new)
    return new_text, list(missing)
