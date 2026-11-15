"""config.toml: data model, loading, validation, and the few edits smartsnap makes to it (spec 5.1, E.3)."""
from __future__ import annotations

import dataclasses
import json
import logging
import os
import re
from typing import Any, Dict, List, Optional

from .errors import Failure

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


def config_from_dict(data: Dict[str, Any]) -> Config:
    data = dict(data)
    kwargs: Dict[str, Any] = {}
    for key, cls in (("retention", Retention), ("check", CheckCfg), ("budget", Budget)):
        if key in data:
            kwargs[key] = _build(cls, data.pop(key), key)
    if "target" in data:
        kwargs["targets"] = [_build(Target, t, "target") for t in data.pop("target")]
    if "exclude" in data:
        kwargs["excludes"] = [_build(Exclude, e, "exclude") for e in data.pop("exclude")]
    known = {f.name for f in dataclasses.fields(Config)}
    extra = sorted(set(data) - known)
    if extra:
        raise Failure("config: unknown key(s): %s" % ", ".join(extra))
    cfg = Config(**dict(data, **kwargs))
    if not isinstance(cfg.subvolumes, list) or not all(isinstance(s, str) for s in cfg.subvolumes):
        raise Failure("config: subvolumes must be a list of strings")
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
_UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


def validate_config(cfg: Config) -> None:
    """Values go into btrbk configs and udev rules; reject anything that could add a line or an option."""
    problems = []
    if not _ABS_PATH_RE.match(cfg.pool):
        problems.append("pool must be an absolute path of plain characters: %r" % cfg.pool)
    if not _NAME_RE.match(cfg.snapshot_dir):
        problems.append("snapshot_dir must be a plain name: %r" % cfg.snapshot_dir)
    if not cfg.subvolumes:
        problems.append("subvolumes must not be empty")
    for sv in cfg.subvolumes:
        if not _NAME_RE.match(sv):
            problems.append("subvolume name must be plain: %r" % sv)
    for what, value in (("retention.local", cfg.retention.local), ("retention.target", cfg.retention.target)):
        if not _RETENTION_RE.match(value):
            problems.append("%s must look like '24h 14d 4w': %r" % (what, value))
    for t in cfg.targets:
        if not _UUID_RE.match(t.luks_uuid):
            problems.append("target %r: luks_uuid is not a UUID: %r" % (t.name, t.luks_uuid))
        if not _UUID_RE.match(t.btrfs_uuid):
            problems.append("target %r: btrfs_uuid is not a UUID: %r" % (t.name, t.btrfs_uuid))
        if not _NAME_RE.match(t.name):
            problems.append("target name must be plain: %r" % t.name)
    if problems:
        raise Failure("configuration cannot be rendered:\n  " + "\n  ".join(problems))


def append_exclude_to_config(config_path: str, path: str, nocow: bool) -> bool:
    """Record the exclusion in config.toml; False if it is already there."""
    if os.path.exists(config_path):
        if any(e.path == path for e in load_config(config_path).excludes):
            return False
        with open(config_path, "r", encoding="utf-8") as fh:
            needs_newline = not fh.read().endswith("\n")
    else:
        os.makedirs(os.path.dirname(config_path), exist_ok=True)
        needs_newline = False
        with open(config_path, "w", encoding="utf-8") as fh:
            fh.write("# smartsnap configuration. `smartsnap install` adds the keys that are missing here\n"
                 "# and changes nothing else.\n")
    with open(config_path, "a", encoding="utf-8") as fh:
        fh.write(("\n" if needs_newline else "") + "\n[[exclude]]\npath = %s\nnocow = %s\n"
                 % (json.dumps(path), "true" if nocow else "false"))
    return True
