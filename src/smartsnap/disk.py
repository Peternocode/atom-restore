"""`disk enroll` and `disk list` (spec 5.2, D5, D6, E.14).

`disk enroll` is the only command that formats anything. It works in two halves: a plan made without
touching the disk (what is on it, why it may or may not be used, the commands), and, after the person has
typed the confirmation, the execution, which cleans up after itself whatever happens.
"""
from __future__ import annotations

import argparse
import dataclasses
import logging
import os
import re
import sys
from typing import Dict, List, NamedTuple, Optional, Tuple

from . import NAME
from .config import Config, Target, update_config
from .context import Context, timer_problem, unit_enabled
from .errors import EXIT_OK, Declined, Failure, PreconditionError, ProgramError
from .blockdev import Entry, luks_devices, lsblk, model_of, system_paths
from .files import atomic_write
from .render import CHECK_TIMER, SEND_TIMER, UDEV_RULE_PATH, render_udev_rules
from .state import STATE_PATH, load_state, update_state
from .target import (mounted_uuid, KEYS_DIR, LABEL, MARKER, MOUNT_OPTIONS, README_NAME, directories, key_path, marker_text, parse_marker,
                     key_opens, luks_opened, mounted, read_passphrase, readme_text)
from .text import columns, human_size, warn
from .ui import discard_typed, terminal_line, yes_no

log = logging.getLogger(NAME)

ENROLL_MOUNT = f"/run/{NAME}/enroll"
ENROLL_MAPPING = f"{NAME}-enroll"
ADOPT_MOUNT = f"/run/{NAME}/adopt"
ADOPT_MAPPING = f"{NAME}-adopt"
_UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")

class EnrollPlan(NamedTuple):
    device: str
    tree: List[Entry]
    size_text: str
    model: str
    phrase: str
    name: Optional[str]  # None: "disk-" and the first 8 characters of the new LUKS UUID, known only after luksFormat


def plan_enroll(ctx: Context, device: str, name: Optional[str]) -> EnrollPlan:
    """Everything that can be established without touching the disk. Refuses with the reason."""
    real = os.path.realpath(device)
    tree = lsblk(ctx, real)
    disk = tree[0]
    reasons: List[str] = []
    mounted = [(e.path, m) for e in tree for m in e.mountpoints]
    if mounted:
        reasons.append("it is mounted (%s); unmount it first" % ", ".join("%s on %s" % pm for pm in mounted))
    if any(e.type == "crypt" for e in tree):
        reasons.append("it is open as an encrypted device (%s); close it first"
                       % ", ".join(e.path for e in tree if e.type == "crypt"))
    overlap = {e.path for e in tree} & system_paths(ctx)
    if overlap:
        reasons.append("it is, or is part of, what the running system stands on (%s)" % ", ".join(sorted(overlap)))
    enrolled = {t.luks_uuid.lower() for t in ctx.cfg.targets}
    if any((e.uuid or "").lower() in enrolled for e in tree):
        reasons.append("it is already an enrolled backup disk")
    if name is not None and name in {t.name for t in ctx.cfg.targets}:
        reasons.append("a backup disk named %r is already enrolled; choose another with --name" % name)
    if reasons:
        raise PreconditionError("will not use %s:\n  %s" % (real, "\n  ".join(reasons)))
    model = model_of(lsblk(ctx, real, inverse=True))
    size_text = human_size(disk.size)
    return EnrollPlan(real, tree, size_text, model, (size_text + " " + model).strip(), name)


def describe(plan: EnrollPlan) -> str:
    lines = ["%s: %s%s" % (plan.device, plan.size_text, " " + plan.model if plan.model else ""),
             "what is on it now (all of it will be destroyed):"]
    lines += columns([(e.path, e.type, human_size(e.size), e.fstype or "-", e.label or "-", e.uuid or "-")
                      for e in plan.tree], "  ", right=(2,))
    return "\n".join(lines)


def planned_commands(plan: EnrollPlan, subvolumes: List[str]) -> List[str]:
    mapper = "/dev/mapper/" + ENROLL_MAPPING
    return [
        "cryptsetup luksFormat --type luks2 --label %s --batch-mode --key-file=- %s   (passphrase on stdin)" % (LABEL, plan.device),
        "cryptsetup luksAddKey --key-file=- %s %s/<luks-uuid>.key   (a generated key file in slot 1)" % (plan.device, KEYS_DIR),
        "cryptsetup open --key-file %s/<luks-uuid>.key %s %s" % (KEYS_DIR, plan.device, ENROLL_MAPPING),
        "mkfs.btrfs -q -L %s %s" % (LABEL, mapper),
        "mount -o %s %s %s" % (MOUNT_OPTIONS, mapper, ENROLL_MOUNT),
        "write %s, README.txt and the directories %s on it" % (MARKER, ", ".join(d + "/" for d in [NAME] + directories(subvolumes))),
        "record the disk as %s in config.json and the rule for it in %s; udevadm control --reload"
        % (repr(plan.name) if plan.name else "disk-<first 8 of the LUKS UUID>", UDEV_RULE_PATH),
        "umount %s; cryptsetup close %s" % (ENROLL_MOUNT, ENROLL_MAPPING),
    ]


def _confirmed(plan: EnrollPlan) -> bool:
    """The person types the size and the model of the disk. There is no --yes for this (D6)."""
    discard_typed()
    print("\nThis erases %s. To go on, type exactly: %s" % (plan.device, plan.phrase))
    typed = sys.stdin.readline().strip() if sys.stdin else ""
    return typed == plan.phrase


def add_target(config_path: str, target: Target) -> Config:
    """config.json with one more enrolled disk (5.2)."""
    return update_config(config_path, lambda cfg: dataclasses.replace(cfg, targets=cfg.targets + [target]))


def execute_enroll(ctx: Context, plan: EnrollPlan, passphrase: str) -> Dict[str, str]:
    r = ctx.runner
    host = ctx.host
    mapper = "/dev/mapper/" + ENROLL_MAPPING
    mount_dir = host.path(ENROLL_MOUNT)
    stage = "nothing was changed on the disk"
    luks_uuid = btrfs_uuid = ""
    try:
        if host.exists(mapper):
            raise PreconditionError("%s exists: another enrollment is open; close it first" % mapper)
        r.run(["cryptsetup", "luksFormat", "--type", "luks2", "--label", LABEL, "--batch-mode", "--key-file=-",
               plan.device], mutating=True, input=passphrase)
        stage = "the disk is now a LUKS container, not yet set up"
        luks_uuid = r.run(["cryptsetup", "luksUUID", plan.device]).stdout.strip().lower()
        if not _UUID_RE.match(luks_uuid):
            raise Failure("cryptsetup gave no usable UUID for %s: %r" % (plan.device, luks_uuid))
        name = plan.name or "disk-" + luks_uuid.replace("-", "")[:8]
        if name in {t.name for t in ctx.cfg.targets}:
            raise Failure("a backup disk named %r is already enrolled; choose another with --name" % name)
        key = key_path(luks_uuid)
        os.makedirs(host.path(KEYS_DIR), mode=0o700, exist_ok=True)
        os.chmod(host.path(KEYS_DIR), 0o700)
        atomic_write(host.path(key), os.urandom(64), 0o400)
        stage = "the disk is a LUKS container (UUID %s) with its key file at %s, not yet set up" % (luks_uuid, key)
        r.run(["cryptsetup", "luksAddKey", "--key-file=-", plan.device, key], mutating=True, input=passphrase)
        # Whatever happens, the disk is not left mounted or open (target.luks_opened, target.mounted).
        with luks_opened(ctx, plan.device, ENROLL_MAPPING, key=key) as mapper:
            r.run(["mkfs.btrfs", "-q", "-L", LABEL, mapper], mutating=True)
            with mounted(ctx, mapper, ENROLL_MOUNT, MOUNT_OPTIONS):
                btrfs_uuid = mounted_uuid(ctx, ENROLL_MOUNT)
                if not _UUID_RE.match(btrfs_uuid):
                    raise Failure("no usable UUID for the new file system: %r" % btrfs_uuid)
                for d in directories(ctx.cfg.subvolumes):
                    os.makedirs(os.path.join(mount_dir, d), exist_ok=True)
                atomic_write(os.path.join(mount_dir, MARKER), marker_text(ctx, luks_uuid, btrfs_uuid, name).encode(), 0o644)
                atomic_write(os.path.join(mount_dir, README_NAME), readme_text(ctx.cfg, luks_uuid, name).encode(), 0o644)
                stage = ("the disk is encrypted and formatted and has its layout, but is not recorded in %s: run "
                         f"`sudo {NAME} disk adopt %s` to record it" % (ctx.config_path, plan.device))
                cfg = add_target(ctx.config_path, Target(luks_uuid, btrfs_uuid, name))
                stage = ("the disk is encrypted, formatted and recorded in %s, but the udev rule that starts a backup when it "
                         f"is plugged in was not written: run `sudo {NAME} install` to write it" % ctx.config_path)
                os.makedirs(os.path.dirname(host.path(UDEV_RULE_PATH)), exist_ok=True)
                atomic_write(host.path(UDEV_RULE_PATH), render_udev_rules(cfg).encode("utf-8"), 0o644)
                r.run(["udevadm", "control", "--reload"], mutating=True)
        stage = "done"
        return {"luks_uuid": luks_uuid, "btrfs_uuid": btrfs_uuid, "key_path": key, "name": name}
    except (ProgramError, OSError) as exc:
        if stage == "nothing was changed on the disk":
            raise
        raise Failure("%s\nState: %s." % (exc, stage))


def cmd_disk_enroll(ctx: Context, args: argparse.Namespace) -> int:
    plan = plan_enroll(ctx, args.device, args.name)
    print(describe(plan))
    print("commands:")
    for c in planned_commands(plan, ctx.cfg.subvolumes):
        print("  " + c)
    if ctx.runner.dry_run:
        print("dry run: nothing was changed")
        return EXIT_OK
    if not _confirmed(plan):
        raise Declined("not confirmed; nothing was changed")
    passphrase = read_passphrase(args)
    result = execute_enroll(ctx, plan, passphrase)
    print("\nenrolled %s as %r (LUKS %s, key file %s)." % (plan.device, result["name"], result["luks_uuid"], result["key_path"]))
    print("Store a copy of the LUKS header off this machine, together with the passphrase:")
    print("  cryptsetup luksHeaderBackup %s --header-backup-file <somewhere safe>" % plan.device)
    print("The key file lives on this machine's encrypted disk and is lost with it; the passphrase is what "
          "opens the backup disk on a new system.")
    print(f"Unplug and plug the disk in again, or run `sudo {NAME} send`, to make the first backup.")
    return EXIT_OK


def cmd_disk_list(ctx: Context, args: argparse.Namespace) -> int:
    cfg = ctx.cfg
    if not cfg.targets:
        print("no backup disk is enrolled")
        return EXIT_OK
    present = luks_devices(ctx)
    targets = load_state(ctx.host.path(STATE_PATH))["targets"]
    rows = []
    for t in cfg.targets:
        s = targets.get(t.luks_uuid, {})
        where = "connected as %s" % present[t.luks_uuid.lower()] if t.luks_uuid.lower() in present else "not connected"
        last = s.get("last_success") or "never"
        free = ", %s free" % human_size(s["free_bytes"]) if isinstance(s.get("free_bytes"), int) else ""
        rows.append((t.name, "LUKS " + t.luks_uuid, where, "last backup: %s%s" % (last, free)))
    for text in columns(rows):
        print(text)
    return EXIT_OK


# --- disk adopt (5.2, step C4) --------------------------------------------------------------------------------

class AdoptPlan(NamedTuple):
    device: str
    luks_uuid: str
    target: Optional[Target]  # its entry in config.json, or None when one is to be added from the marker


def plan_adopt(ctx: Context, device: str) -> AdoptPlan:
    """What can be known without the passphrase. Refuses with the reason."""
    real = os.path.realpath(device)
    tree = lsblk(ctx, real)
    top = tree[0]
    reasons: List[str] = []
    if top.fstype != "crypto_LUKS" or top.label != LABEL:
        reasons.append(f"it is not a {NAME} backup disk (a LUKS container labelled %s); `disk enroll` makes one" % LABEL)
    mounted = [(e.path, m) for e in tree for m in e.mountpoints]
    if mounted:
        reasons.append("it is mounted (%s); unmount it first" % ", ".join("%s on %s" % pm for pm in mounted))
    held = [e.path for e in tree if e.type == "crypt"]
    if held:
        reasons.append("it is open (%s); close it first: cryptsetup close %s" % (", ".join(held), held[0].rsplit("/", 1)[1]))
    if {e.path for e in tree} & system_paths(ctx):
        reasons.append("it is, or is part of, what the running system stands on")
    luks_uuid = (top.uuid or "").lower()
    target = next((t for t in ctx.cfg.targets if t.luks_uuid.lower() == luks_uuid), None)
    if target and ctx.host.exists(key_path(luks_uuid)) and key_opens(ctx, real, 1, key=key_path(luks_uuid)):
        reasons.append(f"it is already this machine's backup disk %s: its key file opens it; `{NAME} send` uses it"
                       % target.name)
    if reasons:
        raise PreconditionError("will not adopt %s:\n  %s" % (real, "\n  ".join(reasons)))
    return AdoptPlan(real, luks_uuid, target)


def read_adopted(ctx: Context, plan: AdoptPlan, passphrase: str) -> Tuple[str, str, List[str]]:
    """Open with the passphrase, read-only: (name, btrfs UUID, snapshots) from the marker and the disk."""
    if not key_opens(ctx, plan.device, 0, passphrase=passphrase):
        raise Failure("the passphrase does not open slot 0 of %s, where `disk enroll` put it; nothing was changed"
                      % plan.device)
    with luks_opened(ctx, plan.device, ADOPT_MAPPING, passphrase=passphrase, readonly=True) as mapper, \
            mounted(ctx, mapper, ADOPT_MOUNT, "ro," + MOUNT_OPTIONS):
        fs_uuid = mounted_uuid(ctx, ADOPT_MOUNT)
        marker = parse_marker(ctx.host.read_text(os.path.join(ADOPT_MOUNT, MARKER)), plan.device)
        name = marker.name
        if marker.luks_uuid != plan.luks_uuid or marker.btrfs_uuid != fs_uuid:
            raise Failure("the marker of %s names another disk (LUKS %s, btrfs %s); this one is LUKS %s, btrfs %s"
                          % (plan.device, marker.luks_uuid or "none", marker.btrfs_uuid or "none", plan.luks_uuid, fs_uuid))
        if plan.target and plan.target.btrfs_uuid.lower() != fs_uuid:
            raise Failure("this machine has %s with btrfs %s, but the disk holds btrfs %s; remove it first (`sudo "
                          f"{NAME} disk remove %s`)" % (plan.target.name, plan.target.btrfs_uuid, fs_uuid, plan.target.name))
        snaps = sorted(n for d in directories(ctx.cfg.subvolumes) for n in (ctx.host.listdir(os.path.join(ADOPT_MOUNT, d)) or []))
        return name, fs_uuid, snaps


def slot_in_use(ctx: Context, device: str, slot: int) -> bool:
    """`cryptsetup luksDump`: the keyslot is listed (LUKS2: a line `  <n>: luks2` in the Keyslots section)."""
    dump = ctx.runner.run(["cryptsetup", "luksDump", device]).stdout
    section = dump.split("Keyslots:", 1)[1] if "Keyslots:" in dump else ""
    section = re.split(r"^\S", section, maxsplit=1, flags=re.M)[0]
    return re.search(r"^\s+%d: " % slot, section, flags=re.M) is not None


def cmd_disk_adopt(ctx: Context, args: argparse.Namespace) -> int:
    plan = plan_adopt(ctx, args.device)
    print(f"%s holds the LUKS container %s of a {NAME} backup disk%s." % (
        plan.device, plan.luks_uuid, " enrolled here as %s" % plan.target.name if plan.target else ""))
    print("This adds a new key file for this machine in slot 1 of its LUKS header, in place of the key that was lost "
          "with the old system; the passphrase in slot 0 and every backup on the disk stay. A system that still has "
          "the old key file can no longer open the disk with it.")
    if ctx.runner.dry_run:
        print("dry run: nothing was changed")
        return EXIT_OK
    passphrase = read_passphrase(args, new=False)
    name, btrfs_uuid, snaps = read_adopted(ctx, plan, passphrase)
    name = plan.target.name if plan.target else name
    if not plan.target and name in {t.name for t in ctx.cfg.targets}:
        raise Failure(f"a backup disk named %r is already enrolled here; remove it first (`sudo {NAME} disk remove %s`)"
                      % (name, name))
    print("the disk %s: %d snapshot(s), the newest %s" % (name, len(snaps), snaps[-1] if snaps else "none"))
    if not yes_no(terminal_line, "Replace the key of %s?" % name):
        raise Declined("not confirmed; nothing was changed")
    r, host, key = ctx.runner, ctx.host, key_path(plan.luks_uuid)
    os.makedirs(host.path(KEYS_DIR), mode=0o700, exist_ok=True)
    os.chmod(host.path(KEYS_DIR), 0o700)
    atomic_write(host.path(key), os.urandom(64), 0o400)
    if slot_in_use(ctx, plan.device, 1):
        r.run(["cryptsetup", "luksKillSlot", "--batch-mode", "--key-file=-", plan.device, "1"], mutating=True,
              input=passphrase)
    r.run(["cryptsetup", "luksAddKey", "--key-slot", "1", "--key-file=-", plan.device, key], mutating=True,
          input=passphrase)
    if not key_opens(ctx, plan.device, 1, key=key):
        raise Failure("the new key file %s does not open slot 1 of %s; the disk still opens with its passphrase. "
                      f"Run `sudo {NAME} disk adopt %s` again" % (key, plan.device, plan.device))
    cfg = add_target(ctx.config_path, Target(plan.luks_uuid, btrfs_uuid, name)) if not plan.target else ctx.cfg
    os.makedirs(os.path.dirname(host.path(UDEV_RULE_PATH)), exist_ok=True)
    atomic_write(host.path(UDEV_RULE_PATH), render_udev_rules(cfg).encode("utf-8"), 0o644)
    r.run(["udevadm", "control", "--reload"], mutating=True)
    print(f"adopted %s (LUKS %s, key file %s). `{NAME} send` backs up to it now." % (name, plan.luks_uuid, key))
    off = timer_problem(ctx, SEND_TIMER)
    if off:
        warn(off)
    return EXIT_OK


def find_target(ctx: Context, name: str) -> Target:
    """The enrolled disk called `name` in `disk list`, or with this LUKS UUID."""
    for t in ctx.cfg.targets:
        if name == t.name or name.lower() == t.luks_uuid.lower():
            return t
    enrolled = ", ".join(t.name for t in ctx.cfg.targets) or "none"
    raise PreconditionError("no enrolled backup disk is called %r (enrolled: %s)" % (name, enrolled))


def cmd_disk_remove(ctx: Context, args: argparse.Namespace) -> int:
    """5.2: this machine stops using an enrolled disk; the disk and its backups are not touched."""
    target = find_target(ctx, args.name)
    key = key_path(target.luks_uuid)
    print("%s (LUKS %s) is no longer used as a backup disk here. Removed:" % (target.name, target.luks_uuid))
    print("  its entry in %s" % ctx.config_path)
    print("  its line of the udev rule %s" % UDEV_RULE_PATH)
    print("  the key file %s" % key)
    print("  its entry in %s" % STATE_PATH)
    print("Not touched: the disk, its LUKS header and every backup on it; it still opens with its passphrase.")
    if ctx.runner.dry_run:
        print("dry run: nothing was changed")
        return EXIT_OK
    if not yes_no(terminal_line, "Remove %s from this system?" % target.name):
        raise Declined("not confirmed; nothing was changed")
    cfg = update_config(ctx.config_path, lambda c: dataclasses.replace(
        c, targets=[t for t in c.targets if t.luks_uuid.lower() != target.luks_uuid.lower()]))
    os.makedirs(os.path.dirname(ctx.host.path(UDEV_RULE_PATH)), exist_ok=True)
    atomic_write(ctx.host.path(UDEV_RULE_PATH), render_udev_rules(cfg).encode("utf-8"), 0o644)
    ctx.runner.run(["udevadm", "control", "--reload"], mutating=True)
    if ctx.host.exists(key):
        os.remove(ctx.host.path(key))
    if ctx.host.exists(STATE_PATH):
        update_state(ctx.host.path(STATE_PATH), lambda state: state["targets"].pop(target.luks_uuid, None))
    print("removed %s." % target.name)
    if not cfg.targets:
        print(f"No backup disk is enrolled now: nothing is backed up until `{NAME} disk enroll` adds one.")
        _offer_timers_off(ctx)
    return EXIT_OK


def _offer_timers_off(ctx: Context) -> None:
    """ADR-0131: the timers belong to no disk and run on with none enrolled; with the last disk gone, offer to stop them.
    Declined or without a terminal they stay (`install` enables them again, 5.2)."""
    timers = [t for t in (SEND_TIMER, CHECK_TIMER) if unit_enabled(ctx, t)]
    if timers and yes_no(terminal_line, "Stop the timers that have nothing to do now (%s)?" % ", ".join(timers)):
        ctx.runner.run(["systemctl", "disable", "--now"] + timers, mutating=True)
        print(f"The timers are off; `sudo {NAME} install` turns them on again after `{NAME} disk enroll`.")
