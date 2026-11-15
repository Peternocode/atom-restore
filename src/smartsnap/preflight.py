"""Checks of the supported configuration (spec 2.3, E.5)."""
from __future__ import annotations

import logging
from typing import Any, List, NamedTuple, Sequence

from .context import Context
from .errors import Failure, PreconditionError, SmartsnapError
from .parsers import parse_btrbk_version, parse_findmnt, parse_fstab, parse_subvolume_list
from .runner import tail

log = logging.getLogger("smartsnap")

MIN_BTRBK = (0, 32)


class CheckResult(NamedTuple):
    name: str
    ok: bool
    detail: str


def _check_ostree(ctx: Context) -> CheckResult:
    ok = ctx.host.exists("/run/ostree-booted")
    return CheckResult("ostree/bootc system", ok, "/run/ostree-booted present" if ok else "/run/ostree-booted missing")


def _check_root(ctx: Context) -> CheckResult:
    ok = ctx.euid == 0
    return CheckResult("running as root", ok, "yes" if ok else "no; run with sudo")


def _check_layout(ctx: Context) -> CheckResult:
    name = "btrfs top-level subvolumes %s" % ", ".join(ctx.cfg.subvolumes)
    if ctx.euid != 0:
        return CheckResult(name, False, "needs root")
    res = ctx.runner.run(["btrfs", "subvolume", "list", ctx.cfg.pool], check=False)
    if res.returncode != 0:
        return CheckResult(name, False, "btrfs subvolume list failed: %s" % tail(res.stderr, 1))
    top = {s.path for s in parse_subvolume_list(res.stdout) if s.top_level == 5}
    missing = [s for s in ctx.cfg.subvolumes if s not in top]
    if missing:
        return CheckResult(name, False, "missing at top level: %s" % ", ".join(missing))
    return CheckResult(name, True, "found")


def _check_fstab(ctx: Context) -> CheckResult:
    name = "fstab mounts subvolumes by name"
    text = ctx.host.read_text("/etc/fstab")
    if text is None:
        return CheckResult(name, False, "/etc/fstab not found")
    entries = parse_fstab(text)
    missing = [s for s in ctx.cfg.subvolumes
               if not any(e.fstype == "btrfs" and e.options.get("subvol") == s for e in entries)]
    if missing:
        return CheckResult(name, False, "no btrfs line with subvol= for: %s" % ", ".join(missing))
    return CheckResult(name, True, "found")


def _check_pool_mounted(ctx: Context) -> CheckResult:
    name = "pool top level mounted at %s" % ctx.cfg.pool
    res = ctx.runner.run(["findmnt", "-J", "-M", ctx.cfg.pool], check=False)
    if res.returncode != 0:
        return CheckResult(name, False, "not a mount point")
    mounts = parse_findmnt(res.stdout)
    if not mounts:
        return CheckResult(name, False, "not a mount point")
    m = mounts[0]
    if m.fstype != "btrfs" or m.options.get("subvolid") != "5":
        return CheckResult(name, False, "mounted, but not btrfs subvolid=5")
    return CheckResult(name, True, "subvolid=5")


def _check_btrbk(ctx: Context) -> CheckResult:
    name = "btrbk >= %d.%d" % MIN_BTRBK
    try:
        res = ctx.runner.run(["btrbk", "--version"], check=False)
    except Failure as exc:
        return CheckResult(name, False, str(exc))
    if res.returncode != 0:
        return CheckResult(name, False, "btrbk --version failed")
    ver = parse_btrbk_version(res.stdout)
    ok = ver[:2] >= MIN_BTRBK
    return CheckResult(name, ok, "found %s" % ".".join(map(str, ver)))


def check_mv_exchange(runner: Any) -> CheckResult:
    """`mv -T --exchange` swaps two names in one step; exclude and restore depend on it. Not part of the
    general preflight (capture and snapshot do not need it): the commands that do need it ask for it."""
    name = "mv supports --exchange"
    res = runner.run(["mv", "--help"], check=False)
    ok = res.returncode == 0 and "--exchange" in res.stdout
    return CheckResult(name, ok, "yes" if ok else "this mv has no --exchange option (a recent coreutils is needed)")


check_btrbk = _check_btrbk  # also used by `install`, which decides for itself whether btrbk is there

# The checks of spec 2.3 by name. A command profile may skip some (`install` has to be able to put btrbk
# on a system that does not have it yet); nothing else may be skipped.
CHECKS = (("ostree", _check_ostree), ("root", _check_root), ("layout", _check_layout),
          ("fstab", _check_fstab), ("pool", _check_pool_mounted), ("btrbk", _check_btrbk))


def run_preflight(ctx: Context, skip: Sequence[str] = ()) -> List[CheckResult]:
    results = []
    for key, fn in CHECKS:
        if key in skip:
            continue
        try:
            results.append(fn(ctx))
        except SmartsnapError as exc:
            results.append(CheckResult(key, False, str(exc)))
    return results


def format_preflight(results: List[CheckResult]) -> str:
    return "\n".join("  [%s] %s: %s" % ("ok" if r.ok else "FAIL", r.name, r.detail) for r in results)


def require_preflight(ctx: Context, skip: Sequence[str] = ()) -> None:
    results = run_preflight(ctx, skip)
    log.debug("preflight:\n%s", format_preflight(results))
    if not all(r.ok for r in results):
        raise PreconditionError("unsupported configuration:\n" + format_preflight(results))
