"""What every command gets: the runner, file access to the host, the configuration, the clock."""
from __future__ import annotations

import dataclasses
import datetime
import os
import stat as statmod
from typing import Callable, Dict, List, Optional, Tuple

from . import NAME
from .config import DEFAULT_CONFIG_PATH, Config
from .errors import Failure, PreconditionError
from .parsers import PasswdEntry, parse_fstab, parse_subvolume_show
from .runner import Runner
from .text import human_size


class Host:
    def __init__(self, root: str = "/") -> None:
        self.root = root

    def path(self, p: str) -> str:
        if self.root == "/":
            return p
        return os.path.join(self.root, p.lstrip("/"))

    def exists(self, p: str) -> bool:
        return os.path.exists(self.path(p))

    def read_text(self, p: str, *, soft: bool = False) -> Optional[str]:
        """Return file text, or None if missing. With soft=True also None on EACCES."""
        try:
            with open(self.path(p), "r", encoding="utf-8", errors="replace") as fh:
                return fh.read()
        except FileNotFoundError:
            return None
        except PermissionError:
            if soft:
                return None
            raise Failure("permission denied: %s" % p)
        except OSError as exc:
            raise Failure("cannot read %s: %s" % (p, exc))

    def listdir(self, p: str) -> Optional[List[str]]:
        try:
            return sorted(os.listdir(self.path(p)))
        except (FileNotFoundError, NotADirectoryError):
            return None
        except PermissionError:
            return None

    def stat_owner(self, p: str) -> Tuple[int, int, int]:
        st = os.stat(self.path(p))
        return st.st_uid, st.st_gid, statmod.S_IMODE(st.st_mode)


@dataclasses.dataclass
class Context:
    runner: Runner
    host: Host
    cfg: Optional[Config]  # None for the portable commands (spec D8), which must not depend on config.json
    euid: int
    environ: Dict[str, str]
    now: Callable[[], datetime.datetime]
    hostname: str
    config_path: str = DEFAULT_CONFIG_PATH


def resolve_user(ctx: Context, etc_passwd: Dict[str, PasswdEntry]) -> PasswdEntry:
    """The user whose data is backed up: `user` of config.json, else the one who ran sudo. Used by capture and install."""
    name = ctx.cfg.user or ctx.environ.get("SUDO_USER")
    if not name or name == "root":
        raise PreconditionError("no user to record: set 'user' in %s or run through sudo" % ctx.config_path)
    if name not in etc_passwd:
        raise Failure("user %r is not in /etc/passwd" % name)
    return etc_passwd[name]


def is_subvolume(runner: Runner, path: str) -> bool:
    """True for the root of any subvolume (`btrfs subvolume show` succeeds only there)."""
    return runner.run(["btrfs", "subvolume", "show", path], check=False).returncode == 0


def subvolume_info(runner: Runner, path: str) -> Optional[Dict[str, str]]:
    """The fields of `btrfs subvolume show` for the subvolume at `path`, or None when it is not one."""
    res = runner.run(["btrfs", "subvolume", "show", path], check=False)
    return parse_subvolume_show(res.stdout) if res.returncode == 0 else None


def system_device(runner: Runner) -> Tuple[str, str]:
    """(device, btrfs UUID) of the system's file system, read at `/sysroot`: `/` itself is composefs and has
    neither (E.21). The pool top level is on this file system."""
    res = runner.run(["findmnt", "-n", "-o", "SOURCE,UUID", "--nofsroot", "/sysroot"], check=False)
    fields = res.stdout.split()
    if res.returncode != 0 or len(fields) != 2:
        raise Failure("cannot tell the device of /sysroot from findmnt: %r" % res.stdout.strip())
    return fields[0], fields[1]


def pool_fstab(ctx: Context, uuid: str) -> Tuple[bool, Optional[str]]:
    """The pool's line in /etc/fstab (E.5): whether there is one, and the source of a line for the pool that is not
    `UUID=<uuid>` (a LUKS UUID, a label, a device name), or None."""
    lines = [e for e in parse_fstab(ctx.host.read_text("/etc/fstab") or "") if e.mountpoint == ctx.cfg.pool]
    wrong = next((e.spec for e in lines if e.spec.lower() != ("UUID=%s" % uuid).lower()), None)
    return bool(lines), wrong


def mv_has_exchange(runner: Runner) -> bool:
    """`mv -T --exchange` swaps two names in one step, which `exclude add` and `restore system` (B5) depend on.
    A feature check, not a version number. Not part of the general preflight: capture and snapshot do not need it."""
    res = runner.run(["mv", "--help"], check=False)
    return res.returncode == 0 and "--exchange" in res.stdout


def selinux_enabled(ctx: Context) -> bool:
    """Whether SELinux is enabled here: the one question the places that set or restore labels ask (`restore path`,
    B4, B6, C1; ADR-0006). Without `selinuxenabled` the answer is no."""
    try:
        return ctx.runner.run(["selinuxenabled"], check=False).returncode == 0
    except Failure:
        return False


def unit_enabled(ctx: Context, unit: str) -> Optional[str]:
    """`systemctl is-enabled`: its answer ("enabled", "enabled-runtime") when the unit is enabled, "" when it is not,
    None when systemctl is not there to ask."""
    try:
        res = ctx.runner.run(["systemctl", "is-enabled", unit], check=False)
    except Failure:
        return None
    state = res.stdout.strip()
    return state if res.returncode == 0 and state.startswith("enabled") else ""


def unit_state(ctx: Context, unit: str) -> Optional[str]:
    """The word `systemctl is-active` answers ("active", "inactive", "failed"); None without systemctl."""
    try:
        return ctx.runner.run(["systemctl", "is-active", unit], check=False).stdout.strip()
    except Failure:
        return None


def unit_active(ctx: Context, unit: str) -> Optional[bool]:
    """Whether the unit runs now, which `enabled` does not say; None without systemctl."""
    state = unit_state(ctx, unit)
    return None if state is None else state == "active"


def timer_problem(ctx: "Context", timer: str) -> Optional[str]:
    """`timer`, the send timer, is not enabled, or not running: a backup disk that stays plugged in is never backed up (Q17)."""
    state = unit_enabled(ctx, timer)
    if state == "":  # None: no systemctl, cannot tell
        return f"%s is not enabled, so a backup disk that stays plugged in is not backed up ({NAME} install " \
            "--enable-timers)" % timer
    if state and unit_active(ctx, timer) is False:
        return "%s is enabled but not running: systemctl start %s" % (timer, timer)
    return None


def fs_usage(ctx: Context, path: str) -> Dict[str, int]:
    """{"used_bytes", "free_bytes"} of the file system at `path`, as it reports them (approximate on btrfs); empty
    when it cannot be read."""
    try:
        st = os.statvfs(ctx.host.path(path))
    except OSError:
        return {}
    return {"used_bytes": (st.f_blocks - st.f_bfree) * st.f_frsize, "free_bytes": st.f_bavail * st.f_frsize}


def tree_bytes(ctx: Context, path: str, what: str) -> Optional[int]:
    """The apparent size of the tree at `path` (`du -sb`), the one way it is measured; None when `du` answers
    nothing readable."""
    out = ctx.runner.run(["du", "-sb", path], what=what).stdout.split()
    return int(out[0]) if out and out[0].isdigit() else None


RESERVE = 1 << 30  # ADR-0129: this much of a file system stays free, for the state, the log and a `subvolume delete`


def short_text(what: str, need: Optional[int], free: Optional[int], where: str) -> Optional[str]:
    """The line that says `what` does not fit `where`, or None when it does, or when either number is not known (a
    failure for want of space is told when it comes, `runner.FULL_DISK_HINT`). The reserve is kept free; the line
    names it only when it alone is the shortage."""
    if need is None or free is None or need <= free - RESERVE:
        return None
    text = "%s needs %s and %s has %s free" % (what, human_size(need), where, human_size(free))
    return text if need > free else text + " (%s of it is kept in reserve)" % human_size(RESERVE)


def shortage(ctx: Context, path: str, what: str, need: Optional[int], where: str, regained: int = 0) -> Optional[str]:
    """`short_text` for the file system at `path`; `regained`: bytes that will be freed first (an unfinished receive
    that is deleted)."""
    free = fs_usage(ctx, path).get("free_bytes")
    return short_text(what, need, None if free is None else free + regained, where)


def pool_usage(ctx: Context) -> Dict[str, int]:
    """Used and free bytes of the pool, under the names `state.json` keeps them by."""
    usage = fs_usage(ctx, ctx.cfg.pool)
    return {"pool_" + k: v for k, v in usage.items()}
