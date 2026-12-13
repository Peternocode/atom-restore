"""`restore system`: a full state onto a fresh installation (spec section 7, E.21).

Run from the backup disk, opened and mounted by hand (7.1). The order: the old machine's configuration from the
disk, the preflight, the pool (Q22), the backup and its bundle, then the phases A (operating system), B (data) and C
(after the reboot), each planned, confirmed, applied and verified, with the progress on the pool (`progress`).
"""
from __future__ import annotations

import argparse
import contextlib
import glob
import os
import shutil
import sys
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import wayback, NAME
from .text import aside_stamp, human_size, shown_day, shown_time, stored_time, warn
from . import transfer
from . import bundle as names
from .bundle import Bundle, open_bundle
from .config import Config, load_config
from .context import Context, fs_usage, is_subvolume, pool_fstab, selinux_enabled, shortage, subvolume_info, system_device, tree_bytes
from .errors import EXIT_OK, Declined, PreconditionError, ProgramError, UsageError, VerificationError
from .files import atomic_write
from .parsers import parse_fstab, parse_passwd, parse_subvolume_list
from .preflight import CHECKS, pool_mount_problem, require_preflight, untested_image_warning
from .progress import (ABANDON_HINT, APPLIED, Progress, RunLog, Step, attach_run_log, begin_receive, clear_unfinished, confirm_choices,
                       continued_line, exchange_step, record_directory, remove_continuation, run_phase, unfinished_size,
                       waiting_for_reboot, want_reboot)
from . import compare, restore_abandon, restore_accounts, restore_disk, restore_etc, restore_selinux, restore_var
from .restore_after import run_phase_c
from .restore_os import PhaseA as OsPhase, booted_deployment, moving_tag_lines, run_phase_a
from .render import pool_fstab_line
from .snapshots import SAVEPOINT, SUBVOLUME_MOUNTS, Snapshot, choose_snapshot, parse_date, resolve_path, target_snapshots
from .ui import LineReader, answer, terminal_line, yes_no

DISK_CONFIG = f"{NAME}/config.json"  # copied to the disk by every send (E.16)


# --- the configuration, the preflight and the pool ------------------------------------------------------------

def disk_config(ctx: Context, backup_root: str) -> Config:
    path = os.path.join(backup_root, DISK_CONFIG)
    if not os.path.isfile(ctx.host.path(path)):
        raise PreconditionError(f"%s not found: %s is not a backup disk written by `{NAME} send`, or not mounted "
                                "there" % (path, backup_root))
    return load_config(ctx.host.path(path))


def plan_pool(ctx: Context) -> Tuple[List[str], Callable[[], None]]:
    """What makes the pool top level mounted and in fstab (7.2, Q22): lines to show and the action; no lines when
    both are in place. A pool line that names another file system stops the run."""
    cfg = ctx.cfg
    device, uuid = system_device(ctx.runner)
    has_line, wrong = pool_fstab(ctx, uuid)
    if wrong:
        raise PreconditionError("/etc/fstab mounts %s from %s, but the system is on UUID=%s; correct or remove that line "
                                "first" % (cfg.pool, wrong, uuid))
    mounted = pool_mount_problem(ctx) is None
    plan: List[str] = []
    if not mounted:
        plan.append("mount the pool top level: mkdir -p %s; mount -o subvolid=5 %s %s" % (cfg.pool, device, cfg.pool))
    new_line = pool_fstab_line(uuid, cfg.pool)
    if not has_line:
        plan.append("add to /etc/fstab (the old file stays as fstab.before-restore.<time>): %s" % new_line)

    def apply() -> None:
        if not mounted:
            ctx.runner.run(["mkdir", "-p", cfg.pool], mutating=True)
            ctx.runner.run(["mount", "-o", "subvolid=5", device, cfg.pool], mutating=True)
        if not has_line and not ctx.runner.dry_run:
            fstab_text = ctx.host.read_text("/etc/fstab") or ""
            fstab = ctx.host.path("/etc/fstab")
            shutil.copy2(fstab, "%s.before-restore.%s" % (fstab, aside_stamp(ctx.now())))
            text = fstab_text if fstab_text.endswith("\n") or not fstab_text else fstab_text + "\n"
            atomic_write(fstab, (text + new_line + "\n").encode())
        if not ctx.runner.dry_run and pool_mount_problem(ctx):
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
    image = bundle.read_json(names.IMAGE)
    return {"home": home.name, "var": var.name, "kind": home.kind, "taken": shown_time(home.taken),
            "reference": image.get("reference"), "version": image.get("version")}


# --- phase B: the data (7.4), `home` -----------------------------------------------------------------------

NOT_BACKED_UP = "NOT-BACKED-UP.txt"
HOME_MOUNT = dict(SUBVOLUME_MOUNTS)["home"]  # where `home` is mounted (3.1, snapshots.SUBVOLUME_MOUNTS)
NOT_BACKED_UP_TEXT = f"""This directory was excluded from the backups ({NAME}, spec 5.7): it is a subvolume of its own,
which snapshots do not contain. `{NAME} restore system` recreated it empty on %s.
Its earlier content was not in the backup and was not restored.
"""


def steam_manifests(ctx: Context, restored: str, excluded: List[Dict[str, Any]]) -> List[str]:
    """ADR-0136: the `appmanifest_*.acf` files of the Steam library whose `steamapps/common` is excluded: Steam lists
    a game with such a file as installed, and its files are not in the backup. Paths as the program names them."""
    found: List[str] = []
    for entry in excluded:
        parts = entry["path"].split("/")
        if parts[-2:] == ["steamapps", "common"]:
            library = os.path.join(restored, *parts[:-1])
            names_ = glob.glob(os.path.join(glob.escape(ctx.host.path(library)), "appmanifest_*.acf"))
            found += [os.path.join(library, os.path.basename(n)) for n in sorted(names_)]
    return found


class PhaseB:
    """B1-B5 for `home` and B8; B5 is `progress.exchange_step`, which `var` (B7) uses too. `var` (B7) and `/etc`
    (B6) are their own modules."""

    def __init__(self, ctx: Context, progress: Progress, bundle: Bundle, home: Snapshot) -> None:
        self.ctx, self.progress, self.bundle, self.home = ctx, progress, bundle, home
        pool = ctx.cfg.pool
        self.snapdir = os.path.join(pool, ctx.cfg.snapshot_dir)
        self.received = os.path.join(self.snapdir, home.name)
        self.restored = os.path.join(pool, "home.restored")

    def check_user(self) -> None:
        """B3, done before anything is received: the user's directory in the backup must belong to the user of
        the same name here, by number (7.1: the same name; E.21: checked on the disk, before gigabytes move)."""
        machine = self.bundle.read_json(names.MACHINE)
        user = machine.get("user") or {}
        name, old_home = user.get("name"), user.get("home") or ""
        passwd = parse_passwd(self.ctx.host.read_text("/etc/passwd") or "")
        if name not in passwd:
            raise PreconditionError("the backup belongs to the user %r, who does not exist here; create the user with "
                                    "that name first (spec 7.1)" % name)
        rel = resolve_path(old_home)[1]  # /home/<user> of the old machine is <user> inside `home` (3.1)
        uid = os.stat(self.ctx.host.path(os.path.join(self.home.path, rel))).st_uid
        if uid != passwd[name].uid:
            raise PreconditionError("%s/ in the backup belongs to uid %d, but %s here has uid %d; give the user the "
                                    "uid %d (usermod -u) before the restore" % (rel, uid, name, passwd[name].uid, uid))

    def excluded(self) -> List[Dict[str, Any]]:
        return [e for e in self.bundle.read_json(names.SUBVOLUMES) if e.get("subvolume") == "home"]

    def steps(self) -> List[Step]:
        ctx = self.ctx

        def received_ok() -> bool:
            info = subvolume_info(ctx.runner, self.received)
            return bool(info) and info.get("Received UUID", "-") != "-"

        def b1_plan() -> List[str]:
            """The size of the backup's home against the free space of the pool (ADR-0129): a receive of hundreds of GB
            that cannot fit is refused here, before the yes, and not found out half way."""
            lines = ["receive %s into %s/ (btrfs send | btrfs receive)" % (self.home.path, self.snapdir)]
            size = (self.progress.state.get("space") or {}).get("home")  # measured by `check_space`
            if size is None:
                size = tree_bytes(ctx, self.home.path, "measuring home of the backup")
            left = unfinished_size(ctx, self.progress, self.received)
            if left is not None:
                lines.append("the unfinished receive of an earlier run (%s) is deleted first" % human_size(left))
            short = shortage(ctx, ctx.cfg.pool, "the home of the backup", size, "the pool", regained=left or 0)
            if short:
                raise PreconditionError("%s; free some space and run the same command again, nothing was changed" % short)
            if size is not None:
                lines.append("needs up to %s on the pool" % human_size(size))
            return lines

        def b1_apply() -> Dict[str, Any]:
            ctx.runner.run(["mkdir", "-p", self.snapdir], mutating=True)
            aside = clear_unfinished(ctx, self.progress, self.received)  # an interrupted receive leaves a subvolume
            begin_receive(self.progress, self.received)
            with transfer.watch("B1 receiving home", (self.progress.state.get("space") or {}).get("home")):
                ctx.runner.pipe(["btrfs", "send", self.home.path], ["btrfs", "receive", self.snapdir], mutating=True,
                                writes=ctx.cfg.pool)
            return {"subvolume": self.received, "interrupted_moved_to": aside}

        def restored_ok() -> bool:
            info, src = subvolume_info(ctx.runner, self.restored), subvolume_info(ctx.runner, self.received)
            return bool(info and src) and info.get("Parent UUID") == src.get("UUID") and "readonly" not in info.get("Flags", "")

        def b2_apply() -> None:
            ctx.runner.run(["btrfs", "subvolume", "snapshot", self.received, self.restored], mutating=True)

        excluded = self.excluded()

        def b4_plan() -> List[str]:
            if not excluded:
                return []
            lines = ["recreate the excluded subvolumes empty, with %s in each: %s"
                     % (NOT_BACKED_UP, ", ".join(e["path"] + (" (no-CoW)" if e.get("nocow") else "") for e in excluded))]
            if any(e["path"].endswith("steamapps/common") for e in excluded):
                lines.append("drop the Steam manifests (appmanifest_*.acf) of the games whose files are not in the backup, "
                             "so that Steam does not list them as installed")
            return lines

        def b4_ok() -> bool:
            return not steam_manifests(ctx, self.restored, excluded) and all(
                is_subvolume(ctx.runner, os.path.join(self.restored, e["path"]))
                and os.path.exists(ctx.host.path(os.path.join(self.restored, e["path"], NOT_BACKED_UP)))
                for e in excluded)

        def b4_apply() -> None:
            for e in excluded:
                self._recreate(e)
            for manifest in steam_manifests(ctx, self.restored, excluded):
                os.remove(ctx.host.path(manifest))  # a file of the writable copy, not of the backup

        b5 = exchange_step(ctx, self.progress, "B5", "home")
        return [Step("B1", b1_plan, b1_apply, received_ok),
                Step("B2", lambda: ["a writable copy of it as %s" % self.restored], b2_apply, restored_ok),
                Step("B4", b4_plan, b4_apply, b4_ok),
                b5]

    def _recreate(self, entry: Dict[str, Any]) -> None:
        ctx = self.ctx
        path = os.path.join(self.restored, entry["path"])
        if os.path.lexists(ctx.host.path(path)) and not is_subvolume(ctx.runner, path):
            if os.listdir(ctx.host.path(path)):
                raise VerificationError("%s is in the backup with content, but was recorded as an excluded subvolume; "
                                        "nothing was put in its place" % path)
            ctx.runner.run(["rmdir", path], mutating=True)
        if not is_subvolume(ctx.runner, path):
            ctx.runner.run(["btrfs", "subvolume", "create", path], mutating=True)
        if entry.get("nocow"):
            ctx.runner.run(["chattr", "+C", path], mutating=True)
        ctx.runner.run(["chown", "%d:%d" % (entry["uid"], entry["gid"]), path], mutating=True)
        ctx.runner.run(["chmod", "%o" % entry["mode"], path], mutating=True)
        if not ctx.runner.dry_run:
            note = ctx.host.path(os.path.join(path, NOT_BACKED_UP))
            atomic_write(note, (NOT_BACKED_UP_TEXT % shown_day(ctx.now())).encode(), 0o644)
            os.chown(note, entry["uid"], entry["gid"])
        # A new subvolume is unlabeled_t, and restorecon here would label by the pool path: ask the policy for the
        # label of the place it will have, /var/home/<path> (E.21)
        if selinux_enabled(ctx):
            final = os.path.join(HOME_MOUNT, entry["path"])
            label = ctx.runner.run(["matchpathcon", "-n", final]).stdout.strip()
            ctx.runner.run(["chcon", "-R", label, path], mutating=True)


def check_fstab(ctx: Context) -> List[str]:
    """B8: every fstab line can be mounted at the next boot: each `subvol=` exists at the top level, each `UUID=` is
    a device (`blkid -U`). `findmnt --verify` is not used: it fails on a fresh installation already (E.21)."""
    res = ctx.runner.run(["btrfs", "subvolume", "list", ctx.cfg.pool])
    top = {sv.path for sv in parse_subvolume_list(res.stdout) if sv.top_level == 5}
    problems = []
    for e in parse_fstab(ctx.host.read_text("/etc/fstab") or ""):
        sub = e.options.get("subvol")
        if e.fstype == "btrfs" and sub and sub.strip("/") not in top:
            problems.append("%s: subvolume %s does not exist" % (e.mountpoint, sub))
        if e.spec.startswith("UUID=") and ctx.runner.run(["blkid", "-U", e.spec[5:]], check=False).returncode != 0:
            problems.append("%s: no device with %s" % (e.mountpoint, e.spec))
    return problems


# --- the command ----------------------------------------------------------------------------------------------

def _command_line(args: argparse.Namespace) -> str:
    device = getattr(args, "device", None)
    parts = [NAME, "restore", "system"] + (["--device", device] if device else ["--backup-root", args.backup_root])
    if args.date:
        parts += ["--date", args.date]
    if getattr(args, "reboot", False):
        parts.append("--reboot")
    if getattr(args, "no_reboot", False):
        parts.append("--no-reboot")
    return " ".join(parts)


def prepare(ctx: Context, args: argparse.Namespace,
            ask: Callable[[str], bool]) -> Optional[Tuple[Progress, Bundle, Snapshot, Snapshot]]:
    """The configuration from the disk, the preflight, the pool, the backup and its bundle, the state. None when
    a dry run stops at the pool, which the later steps need."""
    backup_root = os.path.abspath(args.backup_root)
    ctx.cfg = disk_config(ctx, backup_root)
    require_preflight(ctx, skip=("layout", "pool", "btrbk"))
    untested = untested_image_warning(ctx)  # the system restored onto, not the one backed up (ADR-0038)
    if untested:
        warn(untested)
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
        progress.start(backup, stored_time(ctx.now()))
    progress.state["command"] = _command_line(args)
    progress.state["auto_reboot"] = bool(getattr(args, "reboot", False))
    progress.state["no_reboot"] = bool(getattr(args, "no_reboot", False))
    uuid = restore_disk.luks_uuid(ctx, backup_root)
    progress.state["continue_device"] = "/dev/disk/by-uuid/%s" % uuid if uuid else None
    attach_run_log(progress)
    progress.open_box(ctx.cfg.blackbox.volume, ctx.cfg.pool)
    first = continued_line(ctx, progress)
    if first:
        print(first)
    return progress, bundle, home, var


SCENARIOS = {"r": restore_var.KEEP_IDENTITY, "restore": restore_var.KEEP_IDENTITY,
             "c": restore_var.NEW_IDENTITY, "copy": restore_var.NEW_IDENTITY}


def check_space(ctx: Context, progress: Progress, home: Snapshot, var: Snapshot) -> None:
    """ADR-0132: one sum for the two receives, home and var, against the free space of the pool, before the first
    write; what each step checks alone later (ADR-0129) stays. An unfinished receive of an earlier run is deleted
    first, so it counts as free. The sum is recorded when it fits, so that a rerun does not measure again."""
    if progress.state.get("space") or ctx.runner.dry_run:
        return
    sizes = {}
    for name, snap in (("home", home), ("var", var)):
        size = tree_bytes(ctx, snap.path, "measuring %s of the backup" % name)
        if size is None:
            return  # not known: told when a write fails (ADR-0129)
        sizes[name] = size
    snapdir = os.path.join(ctx.cfg.pool, ctx.cfg.snapshot_dir)
    left = sum(unfinished_size(ctx, progress, os.path.join(snapdir, snap.name)) or 0 for snap in (home, var))
    total = sum(sizes.values())
    short = shortage(ctx, ctx.cfg.pool, "home and var of the backup together", total, "the pool", regained=left)
    if short:
        raise PreconditionError("%s; free some space and run the same command again, nothing was changed" % short)
    print("Space on the pool: home %s + var %s = %s at most; free %s" % (
        human_size(sizes["home"]), human_size(sizes["var"]), human_size(total),
        human_size((fs_usage(ctx, ctx.cfg.pool).get("free_bytes") or 0) + left)))
    progress.state["space"] = sizes
    progress.save()


def run_scenario(ctx: Context, progress: Progress, bundle: Bundle, args: argparse.Namespace, line: LineReader) -> None:
    """ADR-0132: what this restore is, asked once at the start and kept as the identity of the computer (ADR-0061): a
    restore of the backed-up computer (`backup`; it is this one, or it is gone for good) or a copy (`new`; it stays in
    use). The DMI fields are a hint, not the answer. `--identity backup|new` answers it; a dry run and a restore that
    has the answer already ask nothing."""
    if (progress.state.get(restore_var.IDENTITY) or {}).get("answer") or ctx.runner.dry_run:
        return
    item = restore_var.identity(ctx, bundle, getattr(args, "identity", None))
    if getattr(args, "identity", None):
        restore_var.save_identity(progress, item)
        return
    print("What is this restore?")
    print("  restore: the computer of the backup is this one, or it is gone for good (it moved here)")
    print("  copy:    the computer of the backup stays in use; this one gets an identity of its own")
    print("  the machine looks like %s: %s" % ("the same one" if item.default == restore_var.KEEP_IDENTITY else "another one",
                                              "; ".join(item.evidence)))
    chosen = answer(line, "restore or copy? [r/c]", SCENARIOS, None)
    if chosen is None:
        raise Declined("nothing was done; answer the question, or give --identity backup|new")
    item.answer = chosen
    restore_var.save_identity(progress, item)


def run_identity(ctx: Context, progress: Progress, bundle: Bundle, args: argparse.Namespace,
                 line: LineReader) -> restore_var.Identity:
    """The identity of the computer (ADR-0061), one item of the template asked before B6: its answer decides the
    rules with `unless: same machine` in B6 and B7 (E.23). Asked once and stored; `--identity` answers it, over the
    stored answer until B6 is done (section 8: the flags of a run over the answers of earlier runs)."""
    stored = (progress.state.get(restore_var.IDENTITY) or {}).get("answer")
    preset = getattr(args, "identity", None)
    if stored and (not preset or progress.done(restore_etc.STEP)):
        if preset and preset != stored:
            print("/etc was transferred already (B6) with the identity %s; --identity is not applied again" % stored)
        return restore_var.identity(ctx, bundle, stored)
    item = restore_var.identity(ctx, bundle, preset)
    if preset or ctx.runner.dry_run:
        print("The identity of this computer%s:" % (" (dry run: the default)" if not preset else ""))
        for text in item.lines(" "):
            print("  " + text)
        if not ctx.runner.dry_run:
            restore_var.save_identity(progress, item)
        return item

    def show() -> List[str]:
        return ["The identity of this computer:"] + ["  " + text for text in item.lines("1")]

    confirm_choices(progress, restore_var.IDENTITY, line, 1, show, lambda _: item.switch(), False,
                    "the identity", "--identity backup|new")
    restore_var.save_identity(progress, item)
    return item


def run_b6(ctx: Context, progress: Progress, bundle: Bundle, args: argparse.Namespace, line: LineReader,
           same: bool) -> None:
    """B6 with the template of section 8: the list of /etc files is long and is where the choices matter."""
    take, keep = getattr(args, "etc_take", None), getattr(args, "etc_keep", None)
    if progress.done(restore_etc.STEP):
        if take or keep:
            print("/etc was transferred already (B6); --etc-take and --etc-keep are not applied again")
        return
    switches = restore_etc.merge_switches(progress, take, keep)
    booted = booted_deployment(ctx).get("version")
    plan, old_files = restore_etc.build_plan(ctx, progress, bundle, switches, booted, same)
    accounts = restore_accounts.old_texts(old_files)
    if not progress.done(restore_accounts.STEP):
        problems = restore_accounts.plan(ctx, accounts).problems
        if problems:
            raise PreconditionError("the accounts of the backup cannot be merged here: %s" % "; ".join(problems))
    steps = [restore_accounts.step(ctx, progress, accounts), restore_selinux.step(ctx, progress, bundle),
             restore_etc.etc_step(ctx, progress, bundle, plan, old_files)]
    if ctx.runner.dry_run or not steps[-1].plan():
        asker = (lambda _: False) if ctx.runner.dry_run else Asker(line, progress.state.get(APPLIED))
        run_phase(ctx, progress, "Phase B, /etc", steps, asker)
        return
    items = restore_etc.choices(plan)

    def show() -> List[str]:
        first = [line for s in steps[:-1] if not progress.done(s.name) for line in s.plan()]
        return ["Phase B, /etc:"] + ["  " + text for text in first + restore_etc.format_plan(plan)]

    confirm_choices(progress, restore_etc.SWITCHES, line, len(items), show, lambda n: restore_etc.switch(items[n - 1]),
                    bool(take or keep), "/etc", "--etc-take PATH and --etc-keep PATH")
    restore_etc.save_switches(progress, plan)
    run_phase(ctx, progress, "Phase B, /etc", steps, None)


def run_b7(ctx: Context, progress: Progress, bundle: Bundle, var: Snapshot, args: argparse.Namespace,
           line: LineReader, same: bool) -> None:
    """B7 (7.5): the backup's var, whole, except the rows of the list and what `--var-keep` keeps; one plan,
    confirmed with the question of the phase."""
    keep = getattr(args, "var_keep", None)
    if progress.done(restore_var.STEP):
        if keep:
            print("var was restored already (B7); --var-keep is not applied again")
        return
    started = progress.done(restore_var.RECEIVE_STEP)  # confirmed and received: the rest follows without a question
    switches = restore_var.merge_switches(progress, None if started else keep)
    plan = restore_var.build_plan(ctx, bundle, var.path, switches, same, measure=not started, progress=progress)
    if not started:
        problems = plan.problems()
        if problems:
            raise PreconditionError("; ".join(problems))
    steps = restore_var.steps(ctx, progress, plan)
    ask = Asker(line, progress.state.get(APPLIED))

    def confirm(question: str) -> bool:  # the answers are kept once confirmed, before the receive (section 8)
        yes = ask(question)
        if yes:
            restore_var.save_switches(progress, plan)
        return yes

    run_phase(ctx, progress, "Phase B, var", steps, None if started else confirm)


def run_phase_b(ctx: Context, progress: Progress, bundle: Bundle, home: Snapshot, var: Snapshot,
                args: argparse.Namespace, line: LineReader) -> int:
    ask = Asker(line, progress.state.get(APPLIED))
    phase = PhaseB(ctx, progress, bundle, home)
    if not progress.done("B1"):
        phase.check_user()
    run_phase(ctx, progress, "Phase B, the data", phase.steps(), ask)
    same = run_identity(ctx, progress, bundle, args, line).same_machine
    run_b6(ctx, progress, bundle, args, line, same)
    run_b7(ctx, progress, bundle, var, args, line, same)
    if ctx.runner.dry_run:
        print("(dry run: phase C is planned after the reboot of phase B)")
        return EXIT_OK
    if not progress.done("B8"):
        problems = check_fstab(ctx)
        if problems:
            raise VerificationError("/etc/fstab would fail at the next boot: %s" % "; ".join(problems))
        progress.record("B8", checked="every fstab line resolves")
    if progress.state.get("reboot", {}).get("after") != "B":
        wayback.expect_next(ctx, progress)
        wayback.remind(ctx, progress)
    code = run_b9(ctx, progress, ask)
    if code is not None:
        return code
    run_phase_c(ctx, progress, bundle, line, ask, os.path.abspath(args.backup_root), getattr(args, "device", None),
                getattr(args, "flatpak_skip", None))
    wayback.outcome(ctx, progress)
    for text in moving_tag_lines(progress):
        print(text)
    remove_continuation(ctx, progress)
    show_difference(ctx, progress, bundle, home, var, args, compare.AFTER)
    return EXIT_OK


def run_b9(ctx: Context, progress: Progress, ask: Callable[[str], bool]) -> Optional[int]:
    """B9 (7.4): the reboot that mounts the exchanged `home` and `var`. Asked for once; after it, each mount must be
    the subvolume the exchange recorded as the new one (by id, 7.2), else the next boot did not take it."""
    if progress.done("B9"):
        return None
    if progress.state.get("reboot", {}).get("after") != "B":
        return want_reboot(ctx, progress, "B", ask)
    wrong = []
    for mount, key in ((HOME_MOUNT, "exchange_home"), (dict(SUBVOLUME_MOUNTS)["var"], "exchange_var")):
        ex = progress.state.get(key)
        if not ex:
            continue
        got = ctx.runner.run(["btrfs", "inspect-internal", "rootid", mount]).stdout.strip()
        if got != str(ex["new"]):
            wrong.append("%s is subvolume %s, not the restored %s (the one it replaced is kept as %s)"
                         % (mount, got, ex["new"], ex["aside"]))
    if wrong:
        raise VerificationError("after the reboot %s\n%s" % ("; ".join(wrong), ABANDON_HINT))
    progress.record("B9", verified="home and var are the restored subvolumes")
    return None


DIFFERENCE = "difference"  # in the state: {"before": [txt, json], "after": [...]} once written (ADR-0071)


def _inputs(ctx: Context, progress: Progress, bundle: Bundle, home: Snapshot, var: Snapshot, args: argparse.Namespace,
            when: str) -> compare.Inputs:
    stored = (progress.state.get(restore_var.IDENTITY) or {}).get("answer")
    same = restore_var.identity(ctx, bundle, stored or getattr(args, "identity", None)).same_machine
    etc = dict(progress.state.get(restore_etc.SWITCHES) or {}, **{p: restore_etc.KEEP for p in getattr(args, "etc_keep", None) or []})
    kept_var = set(progress.state.get(restore_var.SWITCHES) or {}) | set(getattr(args, "var_keep", None) or [])
    fresh = None
    if when == compare.AFTER:  # the new system's own diff, as B6 took it before it wrote /etc
        path = ctx.host.path(os.path.join(progress.directory, restore_etc.FRESH_DIR, restore_etc.FRESH_DIFF))
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                fresh = fh.read()
    return compare.Inputs(bundle, home.path, var.path, same, when, {p for p, a in etc.items() if a == restore_etc.KEEP},
                          kept_var, fresh)


def show_difference(ctx: Context, progress: Progress, bundle: Bundle, home: Snapshot, var: Snapshot,
                    args: argparse.Namespace, when: str) -> None:
    """The whole difference between the backup and this system (ADR-0057, ADR-0071): before the first question of
    the restore, once (a later run names the file), and after phase C; every line in the progress directory."""
    written = progress.state.get(DIFFERENCE) or {}
    if when in written and not ctx.runner.dry_run:
        if when == compare.BEFORE:
            print("The difference before the restore, line by line: %s" % written[when][0])
        return
    lines = compare.compute(ctx, _inputs(ctx, progress, bundle, home, var, args, when))
    title = {compare.BEFORE: "The difference between the backup and this system, before the restore",
             compare.AFTER: "The difference between the backup and the restored system"}[when]
    print(title + " (7.8):")
    for text in compare.summary(lines):
        print(text)
    if ctx.runner.dry_run:
        print("  (dry run: the lines are not written to a file)")
        return
    if when == compare.BEFORE:
        progress.state["difference_size"] = compare.sizes(lines)  # A0 names it in its plan (step 7 of 10.4)
    paths = compare.write(ctx, progress.directory, lines, when, progress.state.get("backup") or {})
    print("Every line: %s (and %s as data)" % paths)
    written[when] = list(paths)
    progress.state[DIFFERENCE] = written
    progress.save()


def hold_terminal(args: argparse.Namespace, code: int, line: LineReader = terminal_line) -> None:
    """Step 8 of 10.4 (ADR-0130): the terminal the continuation opens at the login closes when the command ends, so a
    refusal or a failure is read only by the one who was quick. When the entry that opens it asked for it
    (`--hold-terminal`) and `restore system` ends with a code other than 0, say what that means and wait for Enter.
    Without a terminal nothing is asked (section 8)."""
    if code == EXIT_OK or not getattr(args, "hold_terminal", False) or getattr(args, "abandon", False):
        return
    print("The restore stopped here: the lines above say why. Nothing is lost: it goes on from this step when the same "
          "command is run again, and the next login opens it by itself. To stop it for good: sudo %s restore system "
          "--abandon" % NAME, file=sys.stderr)
    line("Press Enter to close this window.")


def _asker(line: LineReader) -> Callable[[str], bool]:
    return lambda question: yes_no(line, question)


GATE_NOTE = ("This is the one question of the restore that wants a yes: after it the phases go on by themselves, the "
             "computer restarts when a phase needs it, and what is chosen on the way is printed, not asked.")


class Asker:
    """ADR-0132: the first yes/no of a restore is `Apply?`; once it is answered yes, nothing is asked again, in this run
    and in the runs after the reboots (the state key `applied`). `choice` is for a question that is a choice and not
    a go-ahead: it is always asked."""

    def __init__(self, line: LineReader, applied: bool = False) -> None:
        self.line, self.applied, self.progress = line, bool(applied), None

    def __call__(self, question: str) -> bool:
        if self.applied:
            return True
        print(GATE_NOTE)
        if not yes_no(self.line, "Apply?"):
            return False
        self.applied = True
        self.attach(self.progress)
        return True

    def choice(self, question: str) -> bool:
        return yes_no(self.line, question)

    def attach(self, progress: Optional[Progress]) -> None:
        """The record of the restore, once there is one: it holds the answer over the reboots."""
        self.progress = progress
        if progress is None:
            return
        if progress.state.get(APPLIED):
            self.applied = True
        elif self.applied:
            progress.state[APPLIED] = True
            progress.save()


def cmd_restore_system(ctx: Context, args: argparse.Namespace, line: LineReader = terminal_line) -> int:
    """`--backup-root`: the disk was opened by hand; `--device`: the tool opens it for this run (7.1, E.21)."""
    device = getattr(args, "device", None)
    if getattr(args, "abandon", False):
        if device or args.backup_root:
            raise PreconditionError("--abandon needs no backup disk: give neither --backup-root nor --device")
        return restore_abandon.cmd_abandon(ctx, _asker(line))
    if bool(device) == bool(args.backup_root):
        raise UsageError("give exactly one of --backup-root DIR (the disk opened and mounted by hand) and "
                         "--device DEV (the tool opens it), or --abandon")
    if getattr(args, "passphrase_file", None) and not device:
        raise PreconditionError("--passphrase-file goes with --device")
    done = wayback.finished_restore(ctx)
    if done:  # before the disk is opened: no passphrase for what is finished (ADR-0118)
        print(done)
        return EXIT_OK
    with contextlib.ExitStack() as stack:
        stack.enter_context(RunLog(ctx).recording())
        if not device:
            return _restore(ctx, args, line)
        try:
            root = stack.enter_context(restore_disk.opened(ctx, device, args.passphrase_file))
        except ProgramError as exc:  # the disk cannot be had: when a restore is recorded, say how to stop it (ADR-0119)
            if record_directory(ctx) is not None:
                exc.args = ("%s\n%s" % (exc, ABANDON_HINT),) + exc.args[1:]
            raise
        return _restore(ctx, argparse.Namespace(**dict(vars(args), backup_root=root)), line)


def _restore(ctx: Context, args: argparse.Namespace, line: LineReader) -> int:
    ask = Asker(line)
    prepared = prepare(ctx, args, ask)
    if prepared is None:
        return EXIT_OK
    progress, bundle, home, var = prepared
    ask.attach(progress)
    wayback.say_if_booted_copy(ctx, progress)
    show_difference(ctx, progress, bundle, home, var, args, compare.BEFORE)
    waiting = waiting_for_reboot(ctx, progress)
    if waiting:
        print("Phase %s asked for a reboot, and this is still the same boot." % waiting)
        wayback.remind(ctx, progress)
        return want_reboot(ctx, progress, waiting, ask)
    OsPhase(ctx, bundle).check_image()  # A2 first: a backup of another image changes nothing
    run_scenario(ctx, progress, bundle, args, line)
    check_space(ctx, progress, home, var)
    wayback.keep_current(ctx, progress, ask)
    try:
        code = run_phase_a(ctx, progress, bundle, ask, lambda: wayback.remind(ctx, progress))
        if code is not None:
            return code
        return run_phase_b(ctx, progress, bundle, home, var, args, line)
    finally:
        progress.copy_to_box()  # the text of the run so far, whatever ended it
        if progress.box:
            progress.box.close()
