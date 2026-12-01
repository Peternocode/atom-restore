"""Checks of the supported configuration (spec 2.3, E.5)."""
from __future__ import annotations

import logging
from typing import List, NamedTuple, Optional, Sequence

from . import NAME
from .context import Context
from .errors import Failure, PreconditionError, SmartsnapError
from .parsers import (image_name, parse_btrbk_version, parse_findmnt, parse_fstab, parse_rpm_ostree_status,
                      parse_subvolume_list)
from .runner import tail

log = logging.getLogger(NAME)

MIN_BTRBK = (0, 32)


class CheckResult(NamedTuple):
    name: str
    ok: bool
    detail: str


def _check_ostree(ctx: Context) -> CheckResult:
    ok = ctx.host.exists("/run/ostree-booted")
    return CheckResult("ostree/bootc system", ok, "/run/ostree-booted present" if ok else "/run/ostree-booted missing")


def _check_image(ctx: Context) -> CheckResult:
    """Booted from a container image (2.3; Q26: a system booted from an ostree branch is refused here, at
    `install`, and not by every `send` after it)."""
    name = "booted from a container image"
    res = ctx.runner.run(["rpm-ostree", "status", "--json"], check=False)
    if res.returncode != 0:
        return CheckResult(name, False, "rpm-ostree status failed: %s" % tail(res.stderr, 1))
    try:
        return CheckResult(name, True, parse_rpm_ostree_status(res.stdout)["reference"])
    except Failure as exc:
        return CheckResult(name, False, str(exc))


# The flagships (ADR-0037): the images smartsnap is tested on, a table of meaning (E.10) by image name
# (`parsers.image_name`). {name for the person: image}; a variant of an image is `<image>-<variant>`
# (`bazzite-nvidia-open`, `bazzite-deck-gnome`). Fedora's images of Silverblue and Kinoite join it when they exist
# (M11 step 2, ADR-0038).
FLAGSHIPS = {"Bazzite": "ghcr.io/ublue-os/bazzite"}


def is_flagship(image: str) -> bool:
    return any(image == base or image.startswith(base + "-") for base in FLAGSHIPS.values())


def booted_image(ctx: Context) -> Optional[str]:
    """The name of the booted image (`parsers.image_name`), or None when `rpm-ostree status` cannot tell it: the
    check "booted from a container image" reports that, so here the warning is only left out."""
    res = ctx.runner.run(["rpm-ostree", "status", "--json"], check=False)
    if res.returncode != 0:
        return None
    try:
        return image_name(parse_rpm_ostree_status(res.stdout)["reference"])
    except Failure:
        return None


def untested_image_warning(ctx: Context) -> Optional[str]:
    """The warning of `install` and `restore system` when the booted image is not a flagship (ADR-0037, ADR-0038),
    or None. Not a check of 2.3: such an image is used, not refused."""
    image = booted_image(ctx)
    if image is None or is_flagship(image):
        return None
    return (f"this system runs the image %s, which {NAME} is not tested on (it is tested on %s). It is used as it "
            "is: every plan is still shown before anything changes, so read each one before you confirm it"
            % (image, ", ".join(sorted(FLAGSHIPS))))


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


def pool_mount_problem(ctx: Context) -> Optional[str]:
    """None when the configured pool path is the mounted btrfs top level (`subvolid=5`), else what is wrong.
    The one test of this (2.3); `restore system` asks it before and after mounting the pool (E.21)."""
    res = ctx.runner.run(["findmnt", "-J", "-M", ctx.cfg.pool], check=False)
    mounts = parse_findmnt(res.stdout) if res.returncode == 0 else []
    if not mounts:
        return "not a mount point"
    if mounts[0].fstype != "btrfs" or mounts[0].options.get("subvolid") != "5":
        return "mounted, but not btrfs subvolid=5"
    return None


def _check_pool_mounted(ctx: Context) -> CheckResult:
    problem = pool_mount_problem(ctx)
    return CheckResult("pool top level mounted at %s" % ctx.cfg.pool, problem is None, problem or "subvolid=5")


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


check_btrbk = _check_btrbk  # also used by `install`, which decides for itself whether btrbk is there

# The checks of spec 2.3 by name. A command profile may skip some (`install` has to be able to put btrbk
# on a system that does not have it yet); nothing else may be skipped.
CHECKS = (("ostree", _check_ostree), ("image", _check_image), ("root", _check_root), ("layout", _check_layout),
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
