"""`smartsnap disk enroll` and `disk list` (spec 5.2, D5, D6, E.14).

`disk enroll` is the only command that formats anything. It works in two halves: a plan made without
touching the disk (what is on it, why it may or may not be used, the commands), and, after the person has
typed the confirmation, the execution, which cleans up after itself whatever happens.
"""
from __future__ import annotations

import argparse
import json
import getpass
import logging
import os
import re
import stat as statmod
import sys
from typing import Dict, List, NamedTuple, Optional, Tuple

from .config import Target, load_config
from .config_edit import edit_config, remove_target_from_config, toml_value
from .context import Context
from .errors import EXIT_OK, Declined, Failure, PreconditionError, SmartsnapError
from .blockdev import Entry, luks_devices, lsblk, model_of, system_paths
from .files import atomic_write
from .render import UDEV_RULE_PATH, render_udev_rules
from .runner import tail
from .state import STATE_PATH, load_state, update_state
from .target import KEYS_DIR, MARKER, MOUNT_OPTIONS, directories, key_path, marker_text
from .ui import human_size, terminal_line

log = logging.getLogger("smartsnap")

LABEL = "smartsnap-backup"
ENROLL_MOUNT = "/run/smartsnap/enroll"
ENROLL_MAPPING = "smartsnap-enroll"
ADOPT_MOUNT = "/run/smartsnap/adopt"
ADOPT_MAPPING = "smartsnap-adopt"
MIN_PASSPHRASE = 8
_UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")

README = """\
This disk holds smartsnap backups of a Bazzite system. The disk is encrypted (LUKS2).

Open it on any Linux, with the passphrase:

    cryptsetup open /dev/<this partition> smartsnap-backup
    mount -o compress=zstd:3 /dev/mapper/smartsnap-backup /mnt

What is on it:

    bazzite_home/home.<time>   read-only btrfs snapshots of the home subvolume, oldest to newest
    bazzite_var/var.<time>     the same for the var subvolume
    smartsnap/                 the tool itself (a single Python file), btrbk, and its configuration
    .smartsnap-target          which backup target this is (JSON)

To read a file without the tool, copy it out of a snapshot directory; the snapshots are plain
directory trees:

    cp -a /mnt/bazzite_home/home.<time>/pedro/Documents/file .

With the tool (Python 3.9 or newer, any Linux with btrfs):

    python3 /mnt/smartsnap/smartsnap list --backup-root /mnt
    python3 /mnt/smartsnap/smartsnap restore path <path> --backup-root /mnt

To restore a whole system onto a fresh Bazzite installation, see `restore system` in the tool's help.
Keep a copy of the LUKS header of this disk somewhere else: cryptsetup luksHeaderBackup <device>.
"""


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
    for e in plan.tree:
        lines.append("  %-14s %-5s %9s  %-10s %-18s %s" % (e.path, e.type, human_size(e.size), e.fstype or "-",
                                                           e.label or "-", e.uuid or "-"))
    return "\n".join(lines)


def planned_commands(plan: EnrollPlan) -> List[str]:
    mapper = "/dev/mapper/" + ENROLL_MAPPING
    return [
        "cryptsetup luksFormat --type luks2 --label %s --batch-mode --key-file=- %s   (passphrase on stdin)" % (LABEL, plan.device),
        "cryptsetup luksAddKey --key-file=- %s %s/<luks-uuid>.key   (a generated key file in slot 1)" % (plan.device, KEYS_DIR),
        "cryptsetup open --key-file %s/<luks-uuid>.key %s %s" % (KEYS_DIR, plan.device, ENROLL_MAPPING),
        "mkfs.btrfs -q -L %s %s" % (LABEL, mapper),
        "mount -o %s %s %s" % (MOUNT_OPTIONS, mapper, ENROLL_MOUNT),
        "write %s, README.txt and the directories smartsnap/, bazzite_home/, bazzite_var/ on it" % MARKER,
        "add a [[target]] named %s to config.toml and the rule for it to %s; udevadm control --reload"
        % (repr(plan.name) if plan.name else "disk-<first 8 of the LUKS UUID>", UDEV_RULE_PATH),
        "umount %s; cryptsetup close %s" % (ENROLL_MOUNT, ENROLL_MAPPING),
    ]


def read_passphrase(args: argparse.Namespace, new: bool = True) -> str:
    """From --passphrase-file, or typed on a terminal: a new one twice, with at least MIN_PASSPHRASE characters;
    the one of an existing disk (`disk adopt`) once."""
    if args.passphrase_file:
        try:
            st = os.stat(args.passphrase_file)
            with open(args.passphrase_file, "r", encoding="utf-8") as fh:
                text = fh.read()
        except OSError as exc:
            raise Failure("cannot read %s: %s" % (args.passphrase_file, exc))
        if statmod.S_IMODE(st.st_mode) & 0o077:
            raise Failure("%s is readable by others; make it private (chmod 600) first" % args.passphrase_file)
        passphrase = text[:-1] if text.endswith("\n") else text
    else:
        if not sys.stdin or not sys.stdin.isatty():
            raise PreconditionError("the passphrase is asked for on a terminal; there is none (use --passphrase-file)")
        if not new:
            return getpass.getpass("Passphrase of the backup disk: ")
        passphrase = getpass.getpass("New passphrase for the backup disk: ")
        if getpass.getpass("Again: ") != passphrase:
            raise Failure("the two passphrases differ; nothing was changed")
    if new and len(passphrase) < MIN_PASSPHRASE:
        raise Failure("the passphrase must have at least %d characters; nothing was changed" % MIN_PASSPHRASE)
    return passphrase


def _confirmed(plan: EnrollPlan) -> bool:
    """The person types the size and the model of the disk. There is no --yes for this (D6)."""
    print("\nThis erases %s. To go on, type exactly: %s" % (plan.device, plan.phrase))
    typed = sys.stdin.readline().strip() if sys.stdin else ""
    return typed == plan.phrase


def target_block(luks_uuid: str, btrfs_uuid: str, name: str) -> str:
    return "[[target]]\nluks_uuid = %s\nbtrfs_uuid = %s\nname = %s\n" % (
        toml_value(luks_uuid), toml_value(btrfs_uuid), toml_value(name))


def execute_enroll(ctx: Context, plan: EnrollPlan, passphrase: str) -> Dict[str, str]:
    r = ctx.runner
    host = ctx.host
    mapper = "/dev/mapper/" + ENROLL_MAPPING
    mount_dir = host.path(ENROLL_MOUNT)
    opened = mounted = False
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
        r.run(["cryptsetup", "open", "--key-file", key, plan.device, ENROLL_MAPPING], mutating=True)
        opened = True
        r.run(["mkfs.btrfs", "-q", "-L", LABEL, mapper], mutating=True)
        os.makedirs(mount_dir, exist_ok=True)
        r.run(["mount", "-o", MOUNT_OPTIONS, mapper, ENROLL_MOUNT], mutating=True)
        mounted = True
        btrfs_uuid = r.run(["findmnt", "-n", "-o", "UUID", "-M", ENROLL_MOUNT]).stdout.strip().lower()
        if not _UUID_RE.match(btrfs_uuid):
            raise Failure("no usable UUID for the new file system: %r" % btrfs_uuid)
        for d in directories(ctx.cfg.subvolumes):
            os.makedirs(os.path.join(mount_dir, d), exist_ok=True)
        atomic_write(os.path.join(mount_dir, MARKER), marker_text(ctx, luks_uuid, btrfs_uuid, name).encode(), 0o644)
        atomic_write(os.path.join(mount_dir, "README.txt"), README.encode(), 0o644)
        block = target_block(luks_uuid, btrfs_uuid, name)
        stage = ("the disk is encrypted and formatted and has its layout, but is not recorded in %s. Add this to it "
                 "yourself, then run `udevadm control --reload` after `smartsnap install`:\n%s" % (ctx.config_path, block))
        edit_config(ctx.config_path, block)
        stage = ("the disk is encrypted, formatted and recorded in %s, but the udev rule that starts a backup when it "
                 "is plugged in was not written: run `smartsnap install` to write it" % ctx.config_path)
        cfg = load_config(ctx.config_path)
        os.makedirs(os.path.dirname(host.path(UDEV_RULE_PATH)), exist_ok=True)
        atomic_write(host.path(UDEV_RULE_PATH), render_udev_rules(cfg).encode("utf-8"), 0o644)
        r.run(["udevadm", "control", "--reload"], mutating=True)
        stage = "done"
        return {"luks_uuid": luks_uuid, "btrfs_uuid": btrfs_uuid, "key_path": key, "name": name}
    except (SmartsnapError, OSError) as exc:
        if stage == "nothing was changed on the disk":
            raise
        raise Failure("%s\nState: %s." % (exc, stage))
    finally:
        # Whatever happened, do not leave the disk mounted or open.
        for do, cmd in ((mounted, ["umount", ENROLL_MOUNT]), (opened, ["cryptsetup", "close", ENROLL_MAPPING])):
            if do:
                try:
                    res = r.run(cmd, mutating=True, check=False)
                    if res.returncode != 0:
                        log.warning("`%s` failed: %s", " ".join(cmd), tail(res.stderr, 1))
                except SmartsnapError as exc:
                    log.warning("`%s` failed: %s", " ".join(cmd), exc)


def cmd_disk_enroll(ctx: Context, args: argparse.Namespace) -> int:
    plan = plan_enroll(ctx, args.device, args.name)
    print(describe(plan))
    print("commands:")
    for c in planned_commands(plan):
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
    print("Unplug and plug the disk in again, or run `smartsnap send`, to make the first backup.")
    return EXIT_OK


def cmd_disk_list(ctx: Context, args: argparse.Namespace) -> int:
    cfg = ctx.cfg
    if not cfg.targets:
        print("no backup disk is enrolled")
        return EXIT_OK
    present = luks_devices(ctx)
    targets = load_state(ctx.host.path(STATE_PATH))["targets"]
    for t in cfg.targets:
        s = targets.get(t.luks_uuid, {})
        where = "connected as %s" % present[t.luks_uuid.lower()] if t.luks_uuid.lower() in present else "not connected"
        last = s.get("last_success") or "never"
        free = ", %.1f GiB free" % (s["free_bytes"] / float(1 << 30)) if isinstance(s.get("free_bytes"), int) else ""
        print("%-14s LUKS %s  %s  last backup: %s%s" % (t.name, t.luks_uuid, where, last, free))
    return EXIT_OK


# --- disk adopt (5.2, step C4) --------------------------------------------------------------------------------

class AdoptPlan(NamedTuple):
    device: str
    luks_uuid: str
    target: Optional[Target]  # its [[target]] in config.toml, or None when one is to be added from the marker


def _opens(ctx: Context, device: str, slot: int, key: Optional[str] = None, passphrase: Optional[str] = None) -> bool:
    argv = ["cryptsetup", "open", "--test-passphrase", "--key-slot", str(slot)]
    argv += ["--key-file", key, device] if key else ["--key-file=-", device]
    return ctx.runner.run(argv, check=False, input=passphrase).returncode == 0


def plan_adopt(ctx: Context, device: str) -> AdoptPlan:
    """What can be known without the passphrase. Refuses with the reason."""
    real = os.path.realpath(device)
    tree = lsblk(ctx, real)
    top = tree[0]
    reasons: List[str] = []
    if top.fstype != "crypto_LUKS" or top.label != LABEL:
        reasons.append("it is not a smartsnap backup disk (a LUKS container labelled %s); `disk enroll` makes one" % LABEL)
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
    if target and ctx.host.exists(key_path(luks_uuid)) and _opens(ctx, real, 1, key=key_path(luks_uuid)):
        reasons.append("it is already this machine's backup disk %s: its key file opens it; `smartsnap send` uses it"
                       % target.name)
    if reasons:
        raise PreconditionError("will not adopt %s:\n  %s" % (real, "\n  ".join(reasons)))
    return AdoptPlan(real, luks_uuid, target)


def read_adopted(ctx: Context, plan: AdoptPlan, passphrase: str) -> Tuple[str, str, List[str]]:
    """Open with the passphrase, read-only: (name, btrfs UUID, snapshots) from the marker and the disk."""
    r = ctx.runner
    if not _opens(ctx, plan.device, 0, passphrase=passphrase):
        raise Failure("the passphrase does not open slot 0 of %s, where `disk enroll` put it; nothing was changed"
                      % plan.device)
    mapper = "/dev/mapper/" + ADOPT_MAPPING
    opened = mounted = False
    try:
        r.run(["cryptsetup", "open", "--readonly", "--key-file=-", plan.device, ADOPT_MAPPING], mutating=True,
              input=passphrase)
        opened = True
        os.makedirs(ctx.host.path(ADOPT_MOUNT), exist_ok=True)
        r.run(["mount", "-o", "ro," + MOUNT_OPTIONS, mapper, ADOPT_MOUNT], mutating=True)
        mounted = True
        fs_uuid = r.run(["findmnt", "-n", "-o", "UUID", "-M", ADOPT_MOUNT]).stdout.strip().lower()
        try:
            marker = json.loads(ctx.host.read_text(os.path.join(ADOPT_MOUNT, MARKER)) or "")
        except ValueError:
            marker = None
        if not isinstance(marker, dict) or marker.get("tool") != "smartsnap":
            raise Failure("%s has no smartsnap marker; it is not a smartsnap backup disk" % plan.device)
        name = str(marker.get("name") or "")
        if str(marker.get("luks_uuid", "")).lower() != plan.luks_uuid or str(marker.get("btrfs_uuid", "")).lower() != fs_uuid:
            raise Failure("the marker of %s names another disk (LUKS %s, btrfs %s); this one is LUKS %s, btrfs %s"
                          % (plan.device, marker.get("luks_uuid"), marker.get("btrfs_uuid"), plan.luks_uuid, fs_uuid))
        if plan.target and plan.target.btrfs_uuid.lower() != fs_uuid:
            raise Failure("config.toml has %s with btrfs %s, but the disk holds btrfs %s; edit or remove that [[target]] "
                          "first" % (plan.target.name, plan.target.btrfs_uuid, fs_uuid))
        snaps = sorted(n for d in directories(ctx.cfg.subvolumes) for n in (ctx.host.listdir(os.path.join(ADOPT_MOUNT, d)) or []))
        return name, fs_uuid, snaps
    finally:
        for do, cmd in ((mounted, ["umount", ADOPT_MOUNT]), (opened, ["cryptsetup", "close", ADOPT_MAPPING])):
            if do:
                res = r.run(cmd, mutating=True, check=False)
                if res.returncode != 0:
                    log.warning("`%s` failed: %s", " ".join(cmd), tail(res.stderr, 1))


def slot_in_use(ctx: Context, device: str, slot: int) -> bool:
    """`cryptsetup luksDump`: the keyslot is listed (LUKS2: a line `  <n>: luks2` in the Keyslots section)."""
    dump = ctx.runner.run(["cryptsetup", "luksDump", device]).stdout
    section = dump.split("Keyslots:", 1)[1] if "Keyslots:" in dump else ""
    section = re.split(r"^\S", section, maxsplit=1, flags=re.M)[0]
    return re.search(r"^\s+%d: " % slot, section, flags=re.M) is not None


def cmd_disk_adopt(ctx: Context, args: argparse.Namespace) -> int:
    plan = plan_adopt(ctx, args.device)
    print("%s holds the LUKS container %s of a smartsnap backup disk%s." % (
        plan.device, plan.luks_uuid, " enrolled here as %s" % plan.target.name if plan.target else ""))
    print("This adds a new key file for this machine in slot 1 of its LUKS header, in place of the key that was lost "
          "with the old system; the passphrase in slot 0 and every backup on the disk stay.")
    if ctx.runner.dry_run:
        print("dry run: nothing was changed")
        return EXIT_OK
    passphrase = read_passphrase(args, new=False)
    name, btrfs_uuid, snaps = read_adopted(ctx, plan, passphrase)
    name = plan.target.name if plan.target else name
    if not plan.target and name in {t.name for t in ctx.cfg.targets}:
        raise Failure("a backup disk named %r is already enrolled here; remove it first (`smartsnap disk remove %s`)"
                      % (name, name))
    print("the disk %s: %d snapshot(s), the newest %s" % (name, len(snaps), snaps[-1] if snaps else "none"))
    typed = terminal_line("To go on, type the name of the disk (%s):" % name)
    if typed != name:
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
    if not _opens(ctx, plan.device, 1, key=key):
        raise Failure("the new key file %s does not open slot 1 of %s; the disk still opens with its passphrase. "
                      "Run `smartsnap disk adopt %s` again" % (key, plan.device, plan.device))
    if not plan.target:
        edit_config(ctx.config_path, target_block(plan.luks_uuid, btrfs_uuid, name))
    cfg = load_config(ctx.config_path)
    os.makedirs(os.path.dirname(host.path(UDEV_RULE_PATH)), exist_ok=True)
    atomic_write(host.path(UDEV_RULE_PATH), render_udev_rules(cfg).encode("utf-8"), 0o644)
    r.run(["udevadm", "control", "--reload"], mutating=True)
    print("adopted %s (LUKS %s, key file %s). `smartsnap send` backs up to it now." % (name, plan.luks_uuid, key))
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
    print("  its [[target]] table in %s" % ctx.config_path)
    print("  its line of the udev rule %s" % UDEV_RULE_PATH)
    print("  the key file %s" % key)
    print("  its entry in %s" % STATE_PATH)
    print("Not touched: the disk, its LUKS header and every backup on it; it still opens with its passphrase.")
    if ctx.runner.dry_run:
        print("dry run: nothing was changed")
        return EXIT_OK
    typed = terminal_line("To go on, type the name of the disk (%s):" % target.name)
    if typed != target.name:
        raise Declined("not confirmed; nothing was changed")
    remove_target_from_config(ctx.config_path, target.luks_uuid)
    cfg = load_config(ctx.config_path)
    os.makedirs(os.path.dirname(ctx.host.path(UDEV_RULE_PATH)), exist_ok=True)
    atomic_write(ctx.host.path(UDEV_RULE_PATH), render_udev_rules(cfg).encode("utf-8"), 0o644)
    ctx.runner.run(["udevadm", "control", "--reload"], mutating=True)
    if ctx.host.exists(key):
        os.remove(ctx.host.path(key))
    if ctx.host.exists(STATE_PATH):
        update_state(ctx.host.path(STATE_PATH), lambda state: state["targets"].pop(target.luks_uuid, None))
    print("removed %s." % target.name)
    if not cfg.targets:
        print("No backup disk is enrolled now: nothing is backed up until `smartsnap disk enroll` adds one.")
    return EXIT_OK
