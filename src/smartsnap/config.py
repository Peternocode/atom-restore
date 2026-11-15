"""config.toml: data model, loading, validation, and the few edits smartsnap makes to it (spec 5.1, E.3)."""
from __future__ import annotations

import dataclasses
import json
import logging
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from .errors import Failure
from .files import atomic_write

log = logging.getLogger("smartsnap")

DEFAULT_CONFIG_PATH = "/etc/smartsnap/config.toml"


@dataclasses.dataclass
class Retention:
    local: str = "24h 14d 4w"
    target: str = "14d 8w 6m"


@dataclasses.dataclass
class CheckCfg:
    max_backup_age_days: int = 7
    min_free_local_gib: int = 30
    min_free_target_gib: int = 30


@dataclasses.dataclass
class Budget:
    local_history_gib: int = 100
    spike_days: int = 1


@dataclasses.dataclass
class Target:
    luks_uuid: str
    btrfs_uuid: str
    name: str


@dataclasses.dataclass
class Exclude:
    path: str
    nocow: bool = False


@dataclasses.dataclass
class Config:
    pool: str = "/var/mnt/btr_pool"
    snapshot_dir: str = "_btrbk_snap"
    subvolumes: List[str] = dataclasses.field(default_factory=lambda: ["home", "var"])
    user: Optional[str] = None
    retention: Retention = dataclasses.field(default_factory=Retention)
    check: CheckCfg = dataclasses.field(default_factory=CheckCfg)
    budget: Budget = dataclasses.field(default_factory=Budget)
    targets: List[Target] = dataclasses.field(default_factory=list)
    excludes: List[Exclude] = dataclasses.field(default_factory=list)


def _build(cls: Any, data: Any, where: str) -> Any:
    if not isinstance(data, dict):
        raise Failure("%s: expected a table" % where)
    known = {f.name for f in dataclasses.fields(cls)}
    extra = sorted(set(data) - known)
    if extra:
        raise Failure("%s: unknown key(s): %s" % (where, ", ".join(extra)))
    try:
        return cls(**data)
    except TypeError as exc:
        raise Failure("%s: %s" % (where, exc))


def _tables(data: Any, key: str) -> List[Any]:
    if not isinstance(data, list):
        raise Failure("%s: expected an array of tables ([[%s]])" % (key, key))
    return data


def config_from_dict(data: Dict[str, Any]) -> Config:
    """Build and validate a Config; every command gets a configuration that passed validate_config."""
    data = dict(data)
    kwargs: Dict[str, Any] = {}
    for key, cls in (("retention", Retention), ("check", CheckCfg), ("budget", Budget)):
        if key in data:
            kwargs[key] = _build(cls, data.pop(key), key)
    if "target" in data:
        kwargs["targets"] = [_build(Target, t, "target") for t in _tables(data.pop("target"), "target")]
    if "exclude" in data:
        kwargs["excludes"] = [_build(Exclude, e, "exclude") for e in _tables(data.pop("exclude"), "exclude")]
    known = {f.name for f in dataclasses.fields(Config)}
    extra = sorted(set(data) - known)
    if extra:
        raise Failure("config: unknown key(s): %s" % ", ".join(extra))
    cfg = Config(**dict(data, **kwargs))
    validate_config(cfg)
    return cfg


def load_config(path: str) -> Config:
    """Load config.toml; a missing file gives defaults (install writes the file)."""
    if not os.path.exists(path):
        log.debug("no config at %s, using defaults", path)
        return Config()
    try:
        import tomllib  # Python 3.11+
    except ImportError:
        raise Failure("reading %s needs Python 3.11 or newer (tomllib)" % path)
    try:
        with open(path, "rb") as fh:
            data = tomllib.load(fh)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise Failure("cannot read %s: %s" % (path, exc))
    return config_from_dict(data)


_RETENTION_RE = re.compile(r"^\d+[hdwmy](?: \d+[hdwmy])*$")
_ABS_PATH_RE = re.compile(r"^/[A-Za-z0-9_.@+/-]+$")
_NAME_RE = re.compile(r"^[A-Za-z0-9_.@+-]+$")
_USER_RE = re.compile(r"^[a-z_][a-z0-9_-]*\$?$")
_UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")

# Field annotations (strings, because of `from __future__ import annotations`) and how to check them.
# A field of a type missing here makes every validation fail, so a new kind of field cannot slip through.
_TYPE_CHECKS = {
    "str": lambda v: isinstance(v, str),
    "Optional[str]": lambda v: v is None or isinstance(v, str),
    "int": lambda v: type(v) is int,  # bool is an int in Python; `true` is not a number of days
    "bool": lambda v: isinstance(v, bool),
    "List[str]": lambda v: isinstance(v, list) and all(isinstance(x, str) for x in v),
}


def _type_problems(obj: Any, where: str) -> List[str]:
    problems = []
    for f in dataclasses.fields(obj):
        value = getattr(obj, f.name)
        name = "%s.%s" % (where, f.name) if where else f.name
        if f.type in ("Retention", "CheckCfg", "Budget"):
            if dataclasses.is_dataclass(value):
                problems += _type_problems(value, name)
            else:
                problems.append("%s must be a table, not %r" % (name, value))
        elif f.type.startswith("List[") and f.type[5:-1] in ("Target", "Exclude"):
            for i, item in enumerate(value):
                problems += _type_problems(item, "%s[%d]" % (f.name.rstrip("s"), i))
        elif f.type not in _TYPE_CHECKS:
            problems.append("%s: no type check for %s (add one to _TYPE_CHECKS)" % (name, f.type))
        elif not _TYPE_CHECKS[f.type](value):
            problems.append("%s must be %s, not %r" % (name, f.type, value))
    return problems


def _plain_name(value: str) -> bool:
    return bool(_NAME_RE.match(value)) and value not in (".", "..")


def _plain_abs_path(value: str) -> bool:
    return bool(_ABS_PATH_RE.match(value)) and not any(p in (".", "..") for p in value.split("/"))


def validate_config(cfg: Config) -> None:
    """Reject a configuration that is malformed or whose values could add a line or an option to a
    generated file (btrbk configs, udev rule): plain names and paths, retention like '24h 14d 4w', UUIDs."""
    problems = _type_problems(cfg, "")
    if problems:  # the value checks below assume the types
        raise Failure("invalid configuration:\n  " + "\n  ".join(problems))
    if not _plain_abs_path(cfg.pool):
        problems.append("pool must be an absolute path of plain characters: %r" % cfg.pool)
    if not _plain_name(cfg.snapshot_dir):
        problems.append("snapshot_dir must be a plain name: %r" % cfg.snapshot_dir)
    if not cfg.subvolumes:
        problems.append("subvolumes must not be empty")
    for sv in cfg.subvolumes:
        if not _plain_name(sv):
            problems.append("subvolume name must be plain: %r" % sv)
    if cfg.user is not None and not _USER_RE.match(cfg.user):
        problems.append("user must be a user name: %r" % cfg.user)
    for what, value in (("retention.local", cfg.retention.local), ("retention.target", cfg.retention.target)):
        if not _RETENTION_RE.match(value):
            problems.append("%s must look like '24h 14d 4w': %r" % (what, value))
    for section in (cfg.check, cfg.budget):
        for f in dataclasses.fields(section):
            if getattr(section, f.name) < 0:
                problems.append("%s must not be negative" % f.name)
    names = [t.name for t in cfg.targets]
    for t in cfg.targets:
        if not _UUID_RE.match(t.luks_uuid):
            problems.append("target %r: luks_uuid is not a UUID: %r" % (t.name, t.luks_uuid))
        if not _UUID_RE.match(t.btrfs_uuid):
            problems.append("target %r: btrfs_uuid is not a UUID: %r" % (t.name, t.btrfs_uuid))
        if not _plain_name(t.name):
            problems.append("target name must be plain: %r" % t.name)
        elif names.count(t.name) > 1:
            problems.append("target name %r is used more than once" % t.name)
    for e in cfg.excludes:
        if not os.path.isabs(e.path):
            problems.append("exclude path must be absolute: %r" % e.path)
    if problems:
        raise Failure("invalid configuration:\n  " + "\n  ".join(sorted(set(problems), key=problems.index)))


# Edits of config.toml. The file belongs to the person: smartsnap only appends tables and never rewrites
# what is there, so comments and layout survive. Every edit checks that the result still loads, then
# replaces the file atomically (a timer reading it at the same moment sees the old or the new file).

NEW_CONFIG_HEADER = ("# smartsnap configuration. `smartsnap install` adds the keys that are missing here\n"
                     "# and changes nothing else.\n")


def _parse_toml(text: str, where: str) -> Config:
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
    _parse_toml(new_text, "%s after the edit" % config_path)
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
    "\n# Retention, checks and the change-rate budget have defaults. To change one, uncomment it:\n"
    "# [retention]\n# local  = \"24h 14d 4w\"   # must cover the longest expected absence of the backup disk\n"
    "# target = \"14d 8w 6m\"\n"
    "# [check]\n# max_backup_age_days = 7\n# min_free_local_gib  = 30\n# min_free_target_gib = 30\n"
    "# [budget]\n# local_history_gib = 100\n# spike_days = 1\n")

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


def add_missing_keys(config_path: str, wanted: Dict[str, Any]) -> List[str]:
    """Add the keys of `wanted` that config.toml lacks (the file is created if missing); returns those added."""
    try:
        with open(config_path, "r", encoding="utf-8") as fh:
            text: Optional[str] = fh.read()
    except FileNotFoundError:
        text = None
    except OSError as exc:
        raise Failure("cannot read %s: %s" % (config_path, exc))
    new_text, added = plan_missing_keys(text, wanted, config_path)
    if new_text is not None:
        try:
            os.makedirs(os.path.dirname(config_path), exist_ok=True)
            atomic_write(config_path, new_text.encode("utf-8"))
        except OSError as exc:
            raise Failure("cannot write %s: %s" % (config_path, exc))
    return added
