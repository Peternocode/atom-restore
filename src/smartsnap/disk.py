"""`smartsnap disk enroll` and `disk list` (spec 5.2, D5, D6, E.14).

`disk enroll` is the only command that formats anything. It works in two halves: a plan made without
touching the disk (what is on it, why it may or may not be used, the commands), and, after the person has
typed the confirmation, the execution, which cleans up after itself whatever happens.
"""
from __future__ import annotations

import argparse
import datetime
import getpass
import json
import logging
import os
import re
import stat as statmod
import sys
from typing import Any, Dict, List, NamedTuple, Optional, Set

from .config import edit_config, load_config, toml_value
from .context import Context
from .errors import EXIT_OK, Declined, Failure, PreconditionError, SmartsnapError
from .files import atomic_write
from .parsers import parse_lsblk
from .render import CONFIG_DIR, UDEV_RULE_PATH, render_udev_rules
from .runner import tail
from .state import STATE_PATH, load_state

log = logging.getLogger("smartsnap")

LABEL = "smartsnap-backup"
KEYS_DIR = os.path.join(CONFIG_DIR, "keys")
ENROLL_MOUNT = "/run/smartsnap/enroll"
ENROLL_MAPPING = "smartsnap-enroll"
MARKER = ".smartsnap-target"
MOUNT_OPTIONS = "compress=zstd:3,noatime"
MIN_PASSPHRASE = 8
LSBLK_COLUMNS = "NAME,PATH,SIZE,MODEL,FSTYPE,LABEL,UUID,MOUNTPOINTS,TYPE,TRAN"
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


class Entry(NamedTuple):
    path: str
    name: str
    type: str
    size: int
    model: Optional[str]
    fstype: Optional[str]
    label: Optional[str]
    uuid: Optional[str]
    mountpoints: List[str]
    parent: Optional[str]


def human_size(n: int) -> str:
    gib = n / float(1 << 30)
    return "%.1f TiB" % (gib / 1024) if gib >= 1024 else "%.1f GiB" % gib


def lsblk(ctx: Context, device: str, inverse: bool = False) -> List[Entry]:
    """The device and what is below it (or, `inverse`, what it is made of: the disks and partitions under it)."""
    cmd = ["lsblk", "-J", "-b", "-o", LSBLK_COLUMNS] + (["-s"] if inverse else []) + ["--", device]
    res = ctx.runner.run(cmd, check=False)
    if res.returncode != 0:
        raise Failure("%s is not a block device that lsblk can read: %s" % (device, tail(res.stderr, 1)))
    out = []
    for e in parse_lsblk(res.stdout):
        size = e["size"]
        out.append(Entry(e["path"] or "/dev/" + e["name"], e["name"], e["type"] or "?",
                         int(size) if isinstance(size, (int, str)) and str(size).isdigit() else 0, e["model"],
                         e["fstype"], e["label"], e["uuid"], list(e["mountpoints"]), e["parent"]))
    return out


def model_of(inverse_tree: List[Entry]) -> str:
    """The model of the disk: a partition has none, its disk (an ancestor in the inverse tree) does."""
    for e in inverse_tree:
        if e.model and e.model.strip():
            return e.model.strip()
    return ""


def system_paths(ctx: Context) -> Set[str]:
    """Device paths the running system stands on: whatever the pool, `/`, `/boot` and `/var` are made of."""
    found: Set[str] = set()
    for mountpoint in (ctx.cfg.pool, "/", "/boot", "/var"):
        res = ctx.runner.run(["findmnt", "-n", "-o", "SOURCE", "-M", mountpoint], check=False)
        source = res.stdout.strip().split("[")[0]
        if res.returncode == 0 and source.startswith("/dev/"):
            try:
                found.update(e.path for e in lsblk(ctx, source, inverse=True))
            except Failure:
                found.add(source)
    return found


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


def read_passphrase(args: argparse.Namespace) -> str:
    """From --passphrase-file, or typed twice on a terminal. At least MIN_PASSPHRASE characters."""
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
        passphrase = getpass.getpass("New passphrase for the backup disk: ")
        if getpass.getpass("Again: ") != passphrase:
            raise Failure("the two passphrases differ; nothing was changed")
    if len(passphrase) < MIN_PASSPHRASE:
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


def marker_text(ctx: Context, luks_uuid: str, btrfs_uuid: str, name: str) -> str:
    return json.dumps({"format": 1, "tool": "smartsnap", "target_id": luks_uuid.lower(), "luks_uuid": luks_uuid.lower(),
                       "btrfs_uuid": btrfs_uuid.lower(), "name": name, "hostname": ctx.hostname,
                       "created": ctx.now().strftime("%Y-%m-%dT%H:%M:%SZ")}, indent=2, sort_keys=True) + "\n"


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
        key_path = os.path.join(KEYS_DIR, luks_uuid + ".key")
        os.makedirs(host.path(KEYS_DIR), mode=0o700, exist_ok=True)
        os.chmod(host.path(KEYS_DIR), 0o700)
        atomic_write(host.path(key_path), os.urandom(64), 0o400)
        stage = "the disk is a LUKS container (UUID %s) with its key file at %s, not yet set up" % (luks_uuid, key_path)
        r.run(["cryptsetup", "luksAddKey", "--key-file=-", plan.device, key_path], mutating=True, input=passphrase)
        r.run(["cryptsetup", "open", "--key-file", key_path, plan.device, ENROLL_MAPPING], mutating=True)
        opened = True
        r.run(["mkfs.btrfs", "-q", "-L", LABEL, mapper], mutating=True)
        os.makedirs(mount_dir, exist_ok=True)
        r.run(["mount", "-o", MOUNT_OPTIONS, mapper, ENROLL_MOUNT], mutating=True)
        mounted = True
        btrfs_uuid = r.run(["findmnt", "-n", "-o", "UUID", "-M", ENROLL_MOUNT]).stdout.strip().lower()
        if not _UUID_RE.match(btrfs_uuid):
            raise Failure("no usable UUID for the new file system: %r" % btrfs_uuid)
        for d in ("smartsnap", "bazzite_home", "bazzite_var"):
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
        return {"luks_uuid": luks_uuid, "btrfs_uuid": btrfs_uuid, "key_path": key_path, "name": name}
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
    present: Dict[str, str] = {}
    res = ctx.runner.run(["lsblk", "-J", "-o", "NAME,PATH,UUID,FSTYPE"], check=False)
    if res.returncode == 0:
        for e in parse_lsblk(res.stdout):
            if e["fstype"] == "crypto_LUKS" and e["uuid"]:
                present[e["uuid"].lower()] = e["path"] or "/dev/" + e["name"]
    targets = load_state(ctx.host.path(STATE_PATH))["targets"]
    for t in cfg.targets:
        s = targets.get(t.luks_uuid, {})
        where = "connected as %s" % present[t.luks_uuid.lower()] if t.luks_uuid.lower() in present else "not connected"
        last = s.get("last_success") or "never"
        free = ", %.1f GiB free" % (s["free_bytes"] / float(1 << 30)) if isinstance(s.get("free_bytes"), int) else ""
        print("%-14s LUKS %s  %s  last backup: %s%s" % (t.name, t.luks_uuid, where, last, free))
    return EXIT_OK
