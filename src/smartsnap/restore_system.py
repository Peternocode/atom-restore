"""`smartsnap restore system`: a full state onto a fresh installation (spec section 7, E.21).

Run from the backup disk, opened and mounted by hand (7.1). The order: the old machine's configuration from the
disk, the preflight, the pool (Q22), the backup and its bundle, then the phases A (operating system), B (data) and C
(after the reboot), each planned, confirmed, applied and verified, with the progress on the pool (`progress`).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
from typing import Any, Callable, Dict, List, Optional, Tuple

from .bundle import Bundle, open_bundle
from .config import Config, load_config
from .context import Context
from .errors import EXIT_OK, Declined, Failure, PreconditionError, VerificationError
from .files import atomic_write
from .parsers import image_name, parse_findmnt, parse_fstab, parse_rpm_ostree_status
from .preflight import CHECKS, require_preflight
from .progress import Progress, Step, run_phase
from .render import pool_fstab_line
from .snapshots import SAVEPOINT, Snapshot, choose_snapshot, parse_date, target_snapshots
from .ui import confirm

DISK_CONFIG = "smartsnap/config.toml"  # copied to the disk by every send (E.16)
BOOT_ID = "/proc/sys/kernel/random/boot_id"
# Kernel arguments that belong to one installation and are never carried over (A5, E.21): compared by key.
INSTALL_BOUND_KARGS = frozenset(("root", "ostree", "rd.luks.uuid", "rd.luks.name", "rd.luks.options", "rd.lvm.lv",
                                 "rd.md.uuid", "resume", "BOOT_IMAGE", "initrd"))


# --- the configuration, the preflight and the pool ------------------------------------------------------------

def disk_config(ctx: Context, backup_root: str) -> Config:
    path = os.path.join(backup_root, DISK_CONFIG)
    if not os.path.isfile(ctx.host.path(path)):
        raise PreconditionError("%s not found: %s is not a backup disk written by `smartsnap send`, or not mounted "
                                "there" % (path, backup_root))
    return load_config(ctx.host.path(path))


def _root_device(ctx: Context) -> Tuple[str, str]:
    """(device, btrfs UUID) of the system's file system, read at `/sysroot`: `/` itself is composefs and has
    neither (recorded on the base VM image, E.21)."""
    res = ctx.runner.run(["findmnt", "-n", "-o", "SOURCE,UUID", "--nofsroot", "/sysroot"])
    fields = res.stdout.split()
    if len(fields) != 2:
        raise Failure("cannot tell the device of /sysroot from findmnt: %r" % res.stdout.strip())
    return fields[0], fields[1]


def _pool_mounted(ctx: Context) -> bool:
    res = ctx.runner.run(["findmnt", "-J", "-M", ctx.cfg.pool], check=False)
    if res.returncode != 0:
        return False
    mounts = parse_findmnt(res.stdout)
    return bool(mounts) and mounts[0].fstype == "btrfs" and mounts[0].options.get("subvolid") == "5"


def plan_pool(ctx: Context) -> Tuple[List[str], Callable[[], None]]:
    """What makes the pool top level mounted and in fstab (7.2, Q22): lines to show and the action; no lines when
    both are in place. A pool line that names another file system stops the run."""
    cfg = ctx.cfg
    device, uuid = _root_device(ctx)
    fstab_text = ctx.host.read_text("/etc/fstab") or ""
    lines = [e for e in parse_fstab(fstab_text) if e.mountpoint == cfg.pool]
    for e in lines:
        if e.spec.lower() != ("UUID=%s" % uuid).lower():
            raise PreconditionError("/etc/fstab mounts %s from %s, but the system is on UUID=%s; correct or remove that line "
                                    "first" % (cfg.pool, e.spec, uuid))
    mounted = _pool_mounted(ctx)
    plan: List[str] = []
    if not mounted:
        plan.append("mount the pool top level: mkdir -p %s; mount -o subvolid=5 %s %s" % (cfg.pool, device, cfg.pool))
    new_line = pool_fstab_line(uuid, cfg.pool)
    if not lines:
        plan.append("add to /etc/fstab (the old file stays as fstab.before-restore.<time>): %s" % new_line)

    def apply() -> None:
        if not mounted:
            ctx.runner.run(["mkdir", "-p", cfg.pool], mutating=True)
            ctx.runner.run(["mount", "-o", "subvolid=5", device, cfg.pool], mutating=True)
        if not lines and not ctx.runner.dry_run:
            fstab = ctx.host.path("/etc/fstab")
            shutil.copy2(fstab, "%s.before-restore.%s" % (fstab, ctx.now().strftime("%Y%m%dT%H%M%S")))
            text = fstab_text if fstab_text.endswith("\n") or not fstab_text else fstab_text + "\n"
            atomic_write(fstab, (text + new_line + "\n").encode())
        if not ctx.runner.dry_run and not _pool_mounted(ctx):
            raise VerificationError("%s is still not the mounted pool top level" % cfg.pool)
    return plan, apply


# --- the backup ---------------------------------------------------------------------------------------------

def choose_backup(ctx: Context, backup_root: str, date: Optional[str]) -> Tuple[Snapshot, Snapshot]:
    """A1: the `home` snapshot chosen like `restore path` chooses, and the `var` snapshot of the same stamp and
    kind (E.21)."""
    snaps = sorted(target_snapshots(ctx, backup_root), key=lambda s: s.key)
    pairs = {(s.stamp, s.kind): s for s in snaps if s.subvolume == "var"}
    complete = [s for s in snaps if s.subvolume == "home" and (s.stamp, s.kind) in pairs]
    if not complete:
        raise PreconditionError("no backup with both a home and a var snapshot under %s" % backup_root)
    home = choose_snapshot(complete, "home", parse_date(date) if date else None)
    return home, pairs[(home.stamp, home.kind)]


def describe_backup(home: Snapshot, var: Snapshot, bundle: Bundle) -> Dict[str, Any]:
    image = bundle.read_json("image.json")
    return {"home": home.name, "var": var.name, "kind": home.kind, "taken": home.taken.strftime("%Y-%m-%d %H:%M"),
            "reference": image.get("reference"), "version": image.get("version")}


# --- phase A: the operating system (7.3) ---------------------------------------------------------------------

def rpm_ostree_status(ctx: Context) -> Dict[str, Any]:
    res = ctx.runner.run(["rpm-ostree", "status", "--json"])
    try:
        return json.loads(res.stdout)
    except ValueError as exc:
        raise Failure("rpm-ostree status is not valid JSON: %s" % exc)


def pending_deployment(status: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The deployment the next boot starts when it is not the booted one (staged or simply first in the list)."""
    deps = status.get("deployments", [])
    return deps[0] if deps and not deps[0].get("booted") else None


def kargs_tokens(text: str) -> List[str]:
    return text.split()


def karg_key(token: str) -> str:
    return token.split("=", 1)[0]


def missing_kargs(recorded: str, current: str) -> List[str]:
    """Arguments of the backup that the system does not have, without those bound to an installation (A5)."""
    now = set(kargs_tokens(current))
    return [t for t in kargs_tokens(recorded) if t not in now and karg_key(t) not in INSTALL_BOUND_KARGS]


def version_reference(reference: str, version: str) -> str:
    """The reference of one build: the tag `stable` at `44.20261012.1` becomes `stable-44.20261012.1` (E.21)."""
    last = reference.rsplit("/", 1)[-1]
    if ":" in last:
        base, tag = reference.rsplit(":", 1)
        return "%s:%s-%s" % (base, tag, version)
    return "%s:%s" % (reference, version)


class PhaseA:
    def __init__(self, ctx: Context, bundle: Bundle) -> None:
        self.ctx, self.bundle = ctx, bundle
        self.recorded = bundle.read_json("image.json")
        self.booted = parse_rpm_ostree_status(ctx.runner.run(["rpm-ostree", "status", "--json"]).stdout)

    def check_image(self) -> None:
        """A2: the image name must be the same (2.2)."""
        old, new = image_name(self.recorded["reference"]), image_name(self.booted["reference"])
        if old != new:
            raise PreconditionError("the backup is of %s, this system runs %s; a restore across images is not "
                                    "supported (spec 2.2). Install %s first" % (old, new, old))

    def versions_differ(self) -> bool:
        return self.recorded.get("version") != self.booted.get("version")

    def _current_kargs(self) -> str:
        return self.ctx.runner.run(["rpm-ostree", "kargs"]).stdout

    def _requested(self) -> List[str]:
        deps = rpm_ostree_status(self.ctx).get("deployments", [])
        return list(deps[0].get("requested-packages", [])) if deps else []

    def steps(self, rebase: bool) -> List[Step]:
        ctx, rec = self.ctx, self.recorded
        target = version_reference(rec["reference"], rec.get("version") or "")

        def a3_plan() -> List[str]:
            if not rebase:
                return []
            return ["rebase to the recorded version %s (now %s): rpm-ostree rebase %s"
                    % (rec.get("version"), self.booted.get("version"), target)]

        def a3_apply() -> Dict[str, Any]:
            ctx.runner.run(["rpm-ostree", "rebase", target], mutating=True)
            return {"reference": target}

        def a3_verify() -> bool:
            if not rebase:
                return True
            pending = pending_deployment(rpm_ostree_status(ctx))
            dep = pending or next(d for d in rpm_ostree_status(ctx)["deployments"] if d.get("booted"))
            return dep.get("container-image-reference") == target

        wanted_pkgs = list(rec.get("layered_requested") or [])

        def a4_missing() -> List[str]:
            have = set(self._requested())
            return [p for p in wanted_pkgs if p not in have]

        def a4_plan() -> List[str]:
            missing = a4_missing()
            return ["layer the recorded packages: rpm-ostree install --idempotent %s" % " ".join(missing)] if missing else []

        def a4_apply() -> Dict[str, Any]:
            missing = a4_missing()
            ctx.runner.run(["rpm-ostree", "install", "--idempotent"] + missing, mutating=True)
            return {"packages": missing}

        recorded_kargs = self.bundle.read_text("kargs.txt")

        def a5_missing() -> List[str]:
            return missing_kargs(recorded_kargs, self._current_kargs())

        def a5_plan() -> List[str]:
            missing = a5_missing()
            if not missing:
                return []
            extra = [t for t in kargs_tokens(self._current_kargs())
                     if t not in kargs_tokens(recorded_kargs) and karg_key(t) not in INSTALL_BOUND_KARGS]
            lines = ["add kernel arguments: %s" % " ".join(missing)]
            if extra:
                lines.append("present now and not in the backup, left as they are: %s" % " ".join(extra))
            return lines

        def a5_apply() -> Dict[str, Any]:
            missing = a5_missing()
            ctx.runner.run(["rpm-ostree", "kargs"] + ["--append=%s" % t for t in missing], mutating=True)
            return {"kargs": missing}

        return [Step("A3", a3_plan, a3_apply, a3_verify),
                Step("A4", a4_plan, a4_apply, lambda: not a4_missing()),
                Step("A5", a5_plan, a5_apply, lambda: not a5_missing())]


def verify_a6(ctx: Context, progress: Progress) -> None:
    """After the reboot of phase A: the staged deployment is the booted one, with the arguments and packages."""
    cmdline = kargs_tokens(ctx.host.read_text("/proc/cmdline") or "")
    missing = [t for t in progress.data("A5").get("kargs", []) if t not in cmdline]
    booted = parse_rpm_ostree_status(ctx.runner.run(["rpm-ostree", "status", "--json"]).stdout)
    missing += [p for p in progress.data("A4").get("packages", []) if p not in booted["layered_requested"]]
    reference = progress.data("A3").get("reference")
    if reference and booted["reference"] != reference:
        missing.append(reference)
    if missing:
        raise VerificationError("after the reboot the system does not have what phase A staged: %s; `rpm-ostree "
                                "status` shows which deployment was booted" % " ".join(missing))
    progress.record("A6", verified="booted deployment has the changes of phase A")


# --- reboots --------------------------------------------------------------------------------------------------

def boot_id(ctx: Context) -> str:
    return (ctx.host.read_text(BOOT_ID) or "").strip()


def want_reboot(ctx: Context, progress: Progress, phase: str) -> int:
    if not ctx.runner.dry_run:
        progress.state["reboot"] = {"after": phase, "boot_id": boot_id(ctx)}
        progress.save()
    print("Reboot now, then run the same command again to continue:\n  %s" % progress.state.get("command", ""))
    return EXIT_OK


def waiting_for_reboot(ctx: Context, progress: Progress) -> Optional[str]:
    """The phase whose reboot has not happened yet, or None."""
    reboot = progress.state.get("reboot")
    if reboot and reboot.get("boot_id") == boot_id(ctx):
        return reboot.get("after")
    return None


# --- the command ----------------------------------------------------------------------------------------------

def _command_line(args: argparse.Namespace) -> str:
    parts = ["smartsnap", "restore", "system", "--backup-root", args.backup_root]
    if args.date:
        parts += ["--date", args.date]
    return " ".join(parts)


def prepare(ctx: Context, args: argparse.Namespace, ask: Callable[[str], bool]) -> Optional[Tuple[Progress, Bundle]]:
    """The configuration from the disk, the preflight, the pool, the backup and its bundle, the state. None when
    a dry run stops at the pool, which the later steps need."""
    backup_root = os.path.abspath(args.backup_root)
    ctx.cfg = disk_config(ctx, backup_root)
    require_preflight(ctx, skip=("layout", "pool", "btrbk"))
    plan, apply_pool = plan_pool(ctx)
    if plan:
        print("The pool (spec 7.2):")
        for line in plan:
            print("  " + line)
        if ctx.runner.dry_run:
            print("  (dry run: nothing changed; the later phases need the pool and are not planned)")
            return None
        if not ask("Do this?"):
            raise Declined("the pool was not mounted; nothing changed")
        apply_pool()
    require_preflight(ctx, skip=tuple(k for k, _ in CHECKS if k != "layout"))

    progress = Progress(ctx, ctx.cfg.pool)
    state = progress.load()
    home, var = choose_backup(ctx, backup_root, args.date)
    if state is not None:
        recorded = state["backup"]
        if args.date and (recorded.get("home"), recorded.get("var")) != (home.name, var.name):
            raise PreconditionError("a restore of %s is in progress (%s); run it without --date to continue, or move %s "
                                    "away to start over" % (recorded.get("taken"), recorded.get("home"), progress.directory))
        on_disk = {(s.subvolume, s.name): s for s in target_snapshots(ctx, backup_root)}
        home, var = on_disk[("home", recorded["home"])], on_disk[("var", recorded["var"])]
    bundle = open_bundle(ctx, home.path)
    backup = describe_backup(home, var, bundle)
    print("Backup: %s %s (%s, image %s)" % (backup["taken"], "savepoint" if home.kind == SAVEPOINT else "mirror",
                                             home.name, backup["version"]))
    if state is None:
        progress.start(backup, ctx.now().strftime("%Y-%m-%dT%H:%M:%SZ"))
    progress.state["command"] = _command_line(args)
    return progress, bundle


def run_phase_a(ctx: Context, progress: Progress, bundle: Bundle, ask: Callable[[str], bool]) -> Optional[int]:
    """Phase A; an exit code when the run ends here (a reboot is needed, or a dry run), None to go on."""
    phase_a = PhaseA(ctx, bundle)
    phase_a.check_image()
    if progress.done("A6"):
        return None
    if not progress.done("A3") and "rebase" not in progress.state:
        rebase = False
        if phase_a.versions_differ():
            print("The backup ran %s, this system runs %s." % (phase_a.recorded.get("version"), phase_a.booted.get("version")))
            rebase = not ctx.runner.dry_run and ask("Go back to the version of the backup (a download of the whole image)?")
        progress.state["rebase"] = rebase
    applied = run_phase(ctx, progress, "Phase A, the operating system", phase_a.steps(progress.state["rebase"]), ask)
    if ctx.runner.dry_run:
        print("(dry run: phases B and C are planned after phase A)")
        return EXIT_OK
    if applied or pending_deployment(rpm_ostree_status(ctx)):
        return want_reboot(ctx, progress, "A")
    if progress.state.get("reboot", {}).get("after") == "A":
        verify_a6(ctx, progress)
    else:
        progress.record("A6", skipped="nothing staged")
    return None


def cmd_restore_system(ctx: Context, args: argparse.Namespace, ask: Callable[[str], bool] = confirm) -> int:
    prepared = prepare(ctx, args, ask)
    if prepared is None:
        return EXIT_OK
    progress, bundle = prepared
    waiting = waiting_for_reboot(ctx, progress)
    if waiting:
        print("Phase %s asked for a reboot, and this is still the same boot." % waiting)
        return want_reboot(ctx, progress, waiting)
    code = run_phase_a(ctx, progress, bundle, ask)
    if code is not None:
        return code
    print("Phase B is not implemented yet (milestone M5).")
    return EXIT_OK
