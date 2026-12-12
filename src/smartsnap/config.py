"""config.json: data model, loading, validation and writing (spec 5.1, E.3, ADR-0083).

The file is the program's: commands write it through this model (`install`, `disk enroll`, `disk adopt`, `disk
remove`, `exclude add`, `config set`), never by editing its text, and it is read with `json`, so the portable part
reads it on Python 3.9 (D8)."""
from __future__ import annotations

import dataclasses
import json
import logging
import os
import re
from typing import Any, Callable, Dict, List, Optional

from . import NAME
from . import store
from .errors import Failure
from .files import atomic_write

log = logging.getLogger(NAME)

DEFAULT_CONFIG_PATH = f"/etc/{NAME}/config.json"
CONFIG_FORMAT = 1  # the field `format` of the file (ADR-0079); another number is refused, with no migration


@dataclasses.dataclass
class Mirror:
    """D9, spec 5.3: what the disk keeps besides the newest snapshot, and how often the timer looks for it."""
    target_keep: str = "1d"     # a btrbk schedule: "1d" keeps the first of today and of yesterday; "latest" the newest only
    send_every: str = "daily"   # systemd OnCalendar= of the send timer


@dataclasses.dataclass
class CheckCfg:
    max_backup_age_days: int = 7
    min_free_local_gib: int = 30
    min_free_target_gib: int = 30


@dataclasses.dataclass
class BlackBox:
    """ADR-0117, ADR-0126: where the history of a restore is copied so that it outlives a reinstall: `off`, `on` (the
    volume with the label of `blackbox.LABEL`) or the absolute path of a folder."""
    volume: str = "off"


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
    mirror: Mirror = dataclasses.field(default_factory=Mirror)
    check: CheckCfg = dataclasses.field(default_factory=CheckCfg)
    blackbox: BlackBox = dataclasses.field(default_factory=BlackBox)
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
        raise Failure("%s: expected a list" % key)
    return data


def config_from_dict(data: Dict[str, Any]) -> Config:
    """Build and validate a Config; every command gets a configuration that passed validate_config."""
    data = dict(data)
    kwargs: Dict[str, Any] = {}
    for key, cls in (("mirror", Mirror), ("check", CheckCfg), ("blackbox", BlackBox)):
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
    """Load config.json; a missing file gives defaults (install writes the file)."""
    if not os.path.exists(path):
        log.debug("no config at %s, using defaults", path)
        return Config()
    try:
        with open(path, "rb") as fh:
            data = json.loads(fh.read())
    except (OSError, ValueError) as exc:
        raise Failure("cannot read %s: %s" % (path, exc))
    if not isinstance(data, dict):
        raise Failure("%s: expected an object" % path)
    data = dict(data)
    if data.pop("format", None) != CONFIG_FORMAT:
        raise Failure("%s: not a configuration of format %d" % (path, CONFIG_FORMAT))
    return config_from_dict(data)


def config_to_dict(cfg: Config) -> Dict[str, Any]:
    """The content of config.json: every key, with its value or its default, and the format."""
    data = dataclasses.asdict(cfg)
    data["target"], data["exclude"] = data.pop("targets"), data.pop("excludes")
    if data["user"] is None:
        del data["user"]
    data["format"] = CONFIG_FORMAT
    return data


def save_config(path: str, cfg: Config) -> None:
    """Write config.json atomically, after the validation that every reader does (a timer reading it at the same
    moment sees the old or the new file)."""
    validate_config(cfg)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        atomic_write(path, store.dumps(config_to_dict(cfg)), 0o644)
    except OSError as exc:
        raise Failure("cannot write %s: %s" % (path, exc))


def update_config(path: str, change: Callable[[Config], Optional[Config]]) -> Config:
    """Load, change and write config.json; `change` returns None when nothing is to be written."""
    new = change(load_config(path))
    if new is None:
        return load_config(path)
    save_config(path, new)
    return new


_RETENTION_RE = re.compile(r"^\d+[hdwmy](?: \d+[hdwmy])*$")
# OnCalendar= values: "daily", "*-*-* 12:00:00", "Mon..Fri 18:00"; one line, no `%` (a unit specifier).
_CALENDAR_RE = re.compile(r"^[A-Za-z0-9*:,./ ~-]+$")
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
        if f.type in ("Mirror", "CheckCfg", "BlackBox"):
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
    generated file (btrbk config, units, udev rule): plain names and paths, a btrbk schedule, UUIDs."""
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
    if cfg.mirror.target_keep != "latest" and not _RETENTION_RE.match(cfg.mirror.target_keep):
        problems.append("mirror.target_keep must be \"latest\" or look like '1d' or '7d 4w': %r" % cfg.mirror.target_keep)
    if not _CALENDAR_RE.match(cfg.mirror.send_every):
        problems.append("mirror.send_every must be a systemd calendar value such as \"daily\": %r" % cfg.mirror.send_every)
    if cfg.blackbox.volume not in ("off", "on") and not _plain_abs_path(cfg.blackbox.volume):
        problems.append("blackbox.volume must be \"off\", \"on\" or an absolute path of plain characters: %r"
                        % cfg.blackbox.volume)
    for f in dataclasses.fields(cfg.check):
        if getattr(cfg.check, f.name) < 0:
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
