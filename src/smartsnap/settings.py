"""`config list` and `config set` (spec 5.1, E.4, ADR-0083): the settings that no other command writes, shown and
changed by command, and applied when they are changed.

`config set` validates the value with the whole configuration, writes `config.json`, writes again the generated
files whose text changed (`btrbk.conf`, the timer) and reloads systemd, in one step, as the `*ctl` tools of systemd
do. An invalid value is refused before anything is written.
"""
from __future__ import annotations

import argparse
import dataclasses
from typing import Any, List

from . import NAME, blackbox
from .config import BlackBox, CheckCfg, Config, Mirror, save_config, validate_config
from .context import Context, unit_enabled
from .errors import EXIT_OK, PreconditionError
from .install import FileAction, _action, _write
from .render import BTRBK_CONF, UNIT_DIR, render_all
from .text import columns

# The keys `config set` changes, by table; the other keys have their own commands (5.1).
TABLES = {"mirror": Mirror, "check": CheckCfg, "blackbox": BlackBox}


def settable() -> List[str]:
    return ["%s.%s" % (table, f.name) for table, cls in TABLES.items() for f in dataclasses.fields(cls)]


def _value(cfg: Config, key: str) -> Any:
    table, name = key.split(".", 1)
    return getattr(getattr(cfg, table), name)


def _shown(value: Any) -> str:
    return '"%s"' % value if isinstance(value, str) else str(value)


def list_lines(cfg: Config) -> List[str]:
    """Every setting with its value, `(default)` where it has its default, then what other commands record."""
    default = Config()
    rows = [(key, _shown(_value(cfg, key)), "(default)" if _value(cfg, key) == _value(default, key) else "")
            for key in settable()]
    out = [f"Settings (`sudo {NAME} config set KEY VALUE`):"] + columns(rows, "  ")
    out.append("Recorded by other commands:")
    out += columns([("pool", cfg.pool, "install"), ("snapshot_dir", cfg.snapshot_dir, "install"),
                    ("subvolumes", ", ".join(cfg.subvolumes), "install"), ("user", cfg.user or "none", "install"),
                    ("disks", ", ".join(t.name for t in cfg.targets) or "none", "disk enroll, adopt, remove"),
                    ("exclusions", str(len(cfg.excludes)), "exclude add")], "  ")
    return out


def cmd_config_list(ctx: Context, args: argparse.Namespace) -> int:
    for line in list_lines(ctx.cfg):
        print(line)
    return EXIT_OK


def changed(cfg: Config, key: str, text: str) -> Config:
    """The configuration with `key` set to the value `text`, of the type of the key; refused when the key is not one
    of `config set` or the text is not of its type (exit 3). The validation of the whole is `save_config`'s."""
    if key not in settable():
        raise PreconditionError("%s is not a setting of `config set`; the settings are: %s" % (key, ", ".join(settable())))
    table, name = key.split(".", 1)
    old = getattr(cfg, table)
    kind = {f.name: f.type for f in dataclasses.fields(old)}[name]
    if kind == "int":
        if not text.isdigit():
            raise PreconditionError("%s takes a whole number, not %r" % (key, text))
        value: Any = int(text)
    else:
        value = text
    return dataclasses.replace(cfg, **{table: dataclasses.replace(old, **{name: value})})


def plan_set(ctx: Context, new: Config) -> List[FileAction]:
    """The generated files whose text the change alters, among those `install` wrote (a file not yet written is left
    to `install`)."""
    actions = []
    for path, text in sorted(render_all(new).items()):
        if ctx.host.exists(path):
            action = _action(ctx, path, text.encode("utf-8"), 0o644)
            if action.kind != "unchanged":
                actions.append(action)
    return actions


def cmd_config_set(ctx: Context, args: argparse.Namespace) -> int:
    cfg = ctx.cfg
    new = changed(cfg, args.key, args.value)
    old_value, new_value = _value(cfg, args.key), _value(new, args.key)
    if old_value == new_value:
        print("%s is already %s; nothing was changed" % (args.key, _shown(new_value)))
        if args.key == "blackbox.volume":
            print(blackbox.state_line(ctx, new.blackbox.volume))
        return EXIT_OK
    actions = plan_set(ctx, new)
    timers = sorted({a.path.rsplit("/", 1)[-1] for a in actions if a.path.endswith(".timer")})
    print("%s: %s -> %s" % (args.key, _shown(old_value), _shown(new_value)))
    print("writes %s" % ", ".join([ctx.config_path] + [a.path for a in actions]))
    if any(a.path.startswith(UNIT_DIR) for a in actions):
        print("then reloads systemd%s" % ("" if not timers else " and restarts %s" % ", ".join(timers)))
    if not ctx.host.exists(BTRBK_CONF):
        print(f"the generated files are not written yet: `sudo {NAME} install` writes them")
    if ctx.runner.dry_run:
        validate_config(new)  # what the real run would refuse, refused here too
        print("dry run: nothing was changed")
        return EXIT_OK
    save_config(ctx.config_path, new)
    print("  wrote %s" % ctx.config_path)
    if args.key == "blackbox.volume":
        ctx.cfg = new  # the end entry of this command goes where the new settings say (ADR-0147)
        getattr(args, "notes", {}).update(OLD=_shown(old_value), NEW=_shown(new_value))
        for line in blackbox.told(new.blackbox.volume) + [blackbox.state_line(ctx, new.blackbox.volume)]:
            print(line)
    for a in actions:
        _write(ctx, a)
    if any(a.path.startswith(UNIT_DIR) for a in actions):
        ctx.runner.run(["systemctl", "daemon-reload"], mutating=True)
        for timer in timers:
            if unit_enabled(ctx, timer):
                ctx.runner.run(["systemctl", "restart", timer], mutating=True)
    return EXIT_OK

