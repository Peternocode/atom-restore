"""The backup target: what an enrolled disk looks like, how to tell that a disk is the one that was enrolled, and its
passphrase (spec 4.2, 5.5, D6, E.14, E.16). `disk enroll` writes this layout, `send` verifies it before it writes
anything, `disk adopt` and `restore system --device` open the disk with the passphrase.
"""
from __future__ import annotations

import argparse
import contextlib
import getpass
import json
import logging
import os
import stat as statmod
import sys
from typing import Any, Iterator, List, NamedTuple, Optional

from . import NAME
from . import store
from .config import Config, Target
from .context import Context
from .errors import Failure, PreconditionError, ProgramError, WrongPassphrase
from .parsers import TARGET_DIR_PREFIX
from .render import CONFIG_DIR, HANDS_OFF, HANDS_ON
from .runner import tail
from .text import stored_time

log = logging.getLogger(NAME)

LABEL = f"{NAME}-backup"  # of the LUKS container and of the btrfs inside it
MARKER = f".{NAME}-target"
KEYS_DIR = os.path.join(CONFIG_DIR, "keys")
MOUNT_OPTIONS = "compress=zstd:3,noatime"
TOOL_DIR = NAME  # the tool, btrbk and the configuration, refreshed by every `send`
MARKER_FORMAT = 1
MIN_PASSPHRASE = 8


def key_path(luks_uuid: str) -> str:
    return os.path.join(KEYS_DIR, luks_uuid.lower() + ".key")


# --- opening the disk: the one place for `cryptsetup open` and the mount of a backup disk (E.14) -----------------
# `send`, `disk enroll`, `disk adopt` and `restore system --device` each open the disk under a mapping of their own;
# what is opened or mounted is released at the end of the block, also on an error, and a failing release is logged,
# never raised, so that it cannot hide the error that ended the block. `mutating` False: the step runs in a dry run
# too (`restore system --dry-run` reads the disk).

def _soft(ctx: Context, cmd: List[str], mutating: bool) -> bool:
    """Run a release command; a failure is logged, never raised."""
    try:
        res = ctx.runner.run(cmd, mutating=mutating, check=False)
    except ProgramError as exc:
        log.warning("`%s` failed: %s", " ".join(cmd), exc)
        return False
    if res.returncode != 0:
        log.warning("`%s` failed: %s", " ".join(cmd), tail(res.stderr, 1))
        return False
    return True


def unmount(ctx: Context, mount: str, mutating: bool = True) -> None:
    """A mount that will not go (a disk pulled out during a transfer answers with errors) is detached lazily, or its
    mapping could not be closed (T-plug)."""
    if not _soft(ctx, ["umount", mount], mutating):
        _soft(ctx, ["umount", "-l", mount], mutating)


def close_mapping(ctx: Context, mapping: str, mutating: bool = True) -> None:
    _soft(ctx, ["cryptsetup", "close", mapping], mutating)


def key_opens(ctx: Context, device: str, slot: int, key: Optional[str] = None, passphrase: Optional[str] = None) -> bool:
    """Whether the key file or the passphrase opens key slot `slot` of `device`; nothing is opened."""
    argv = ["cryptsetup", "open", "--test-passphrase", "--key-slot", str(slot)]
    argv += ["--key-file", key, device] if key else ["--key-file=-", device]
    return ctx.runner.run(argv, check=False, input=passphrase).returncode == 0


@contextlib.contextmanager
def luks_opened(ctx: Context, device: str, mapping: str, key: Optional[str] = None, passphrase: Optional[str] = None,
                readonly: bool = False, mutating: bool = True) -> Iterator[str]:
    """`/dev/mapper/<mapping>` of `device` while the block runs, opened with the key file `key` or `passphrase`."""
    argv = ["cryptsetup", "open"] + (["--readonly"] if readonly else [])
    argv += ["--key-file", key] if key else ["--key-file=-"]
    res = ctx.runner.run(argv + [device, mapping], mutating=mutating, check=False, input=None if key else passphrase)
    if res.returncode != 0:
        wrong = WrongPassphrase if res.returncode == 2 and not key else Failure
        raise wrong("%s could not be opened with %s: %s" % (device, "its key file %s" % key if key else
                                                            "that passphrase", tail(res.stderr, 1)))
    try:
        yield "/dev/mapper/" + mapping
    finally:
        close_mapping(ctx, mapping, mutating)


def mounted_uuid(ctx: Context, mount: str) -> str:
    """The UUID of the file system mounted at `mount`, as markers and the configuration write it."""
    return ctx.runner.run(["findmnt", "-n", "-o", "UUID", "-M", mount]).stdout.strip().lower()


@contextlib.contextmanager
def mounted(ctx: Context, source: str, mount: str, options: str, mutating: bool = True) -> Iterator[str]:
    """`source` mounted at `mount` (made if missing) while the block runs; yields `mount`."""
    os.makedirs(ctx.host.path(mount), exist_ok=True)
    ctx.runner.run(["mount", "-o", options, source, mount], mutating=mutating)
    try:
        yield mount
    finally:
        unmount(ctx, mount, mutating)


def subvolume_dir(subvolume: str) -> str:
    return TARGET_DIR_PREFIX + subvolume


def directories(subvolumes: List[str]) -> List[str]:
    """The directories of the layout, in the order they are made."""
    return [TOOL_DIR] + [subvolume_dir(sv) for sv in subvolumes]


README_NAME = "README.txt"


def readme_text(cfg: Config, luks_uuid: str, name: str, newest: Optional[str] = None,
                image: Optional[str] = None, not_restored: Optional[List[str]] = None) -> str:
    """README.txt of a backup disk (spec 4.2, E.22): read by a person who has lost the machine and has opened this
    disk, so it begins with the one command that restores the system. Written by `disk enroll` and by every `send`;
    `newest` is the name of the newest `home` snapshot that `send` left on the disk (none on a fresh disk), so the
    example of copying a file names a real directory. `image` is the name of the booted image
    as the capture of `send` read it (`capture.Bundle`): the system to install is named by it, not by a list of
    systems (M11, 10.3); `disk enroll` takes no capture and gives none, and the first `send` replaces its text.
    `not_restored`: the lines of the list of differences of that capture (`differences.lines`, E.23), or None."""
    user = cfg.user or "<user>"
    device = "/dev/disk/by-uuid/%s" % luks_uuid.lower()
    tool = f"/run/media/$USER/%s/%s/{NAME}" % (LABEL, TOOL_DIR)
    home, var = subvolume_dir("home"), subvolume_dir("var")
    keep = cfg.mirror.target_keep
    layout = [(home + "/home.<time>", "/var/home: " + ("only the newest" if keep == "latest" else
                                                       "the newest, and the earlier ones target_keep = \"%s\" keeps" % keep)),
              (home + "/home-savepoint.<time>", f"savepoints: kept until `{NAME} savepoint remove`"),
              (var + "/var.<time>", "/var, the same way"),
              (var + "/var-savepoint.<time>", ""),
              (TOOL_DIR + "/", "the tool, btrbk, the configuration of the machine, the list of differences"),
              (TOOL_DIR + "/manifests/", "the list of the files of each savepoint of home (above)"),
              (MARKER, "which disk this is (JSON)"),
              (README_NAME, "this text")]
    return f"""\
This is the {NAME} backup disk "{{name}}" of user {{user}} on {{system}}.
It is encrypted (LUKS2): its passphrase opens it. Keep a copy of its LUKS header somewhere else:
    sudo cryptsetup luksHeaderBackup {{device}} --header-backup-file <file>

RESTORE THE WHOLE SYSTEM ONTO A FRESH INSTALLATION

1. Install the same system, with disk encryption, and a user named {{user}}. It has to boot
   {{same}}: the restore refuses another one.
2. Open this disk in the file manager (it asks for the passphrase), then run in a terminal:

    sudo python3 {{tool}} restore system --device {{device}} --reboot

   (If the file manager shows the disk under another name, put that name in the path.) It shows each
   plan and asks before it changes anything; it reboots by itself when it needs to (once or twice), and
   after each reboot and login a terminal opens with the same command and asks for the passphrase. Nothing
   is deleted: what it replaces is kept as home.before-restore.<time> and var.before-restore.<time>.
   Without --reboot it asks before each reboot.

READ A FILE WITHOUT THE TOOL

The snapshots are plain read-only directory trees, one per backup; list them, then copy out what you need
{{which}}:
    ls /run/media/$USER/{{label}}/{{home}}/
    cp -a /run/media/$USER/{{label}}/{{home}}/{{example}}/{{user}}/Documents/file .
On another Linux, open the disk by hand (read-only, so the backup stays as it is):
    sudo cryptsetup open --readonly {{device}} {NAME}-backup
    sudo mount -o ro /dev/mapper/{NAME}-backup /mnt
With the tool, which needs only Python 3.9 or newer and btrfs:
    python3 /mnt/{{tooldir}}/{NAME} list --backup-root /mnt
    python3 /mnt/{{tooldir}}/{NAME} restore path <path> --date <date> --backup-root /mnt --to <dir>

CHECK A COPY OF home WITHOUT THE TOOL

Each savepoint has a list of every file of its home, made on the old system from the snapshot by standard
tools only: {{tooldir}}/manifests/, made by {{tooldir}}/manifest.sh, which says how. Make the same list of a copy
and compare; no output means the copy is the same in every byte, owner, mode, attribute and label:
    cd /run/media/$USER/{{label}}
    sudo sh {{tooldir}}/manifest.sh {{home}}/home-savepoint.<time> > /tmp/copy.txt
    diff {{tooldir}}/manifests/home-savepoint.<time>.txt /tmp/copy.txt
After a restore from a savepoint, the copy that came back is {{snapshots}}/home-savepoint.<time>
on the new system: put that path in the second line. The lists cover home only: /var and /etc are joined
with the new system's own by design (below).

WORK ON THIS DISK BY HAND

On the machine that backs up to it, first keep the backups from starting by themselves (a backup already
running goes on: let it end):
    {{hands_off}}
When done:
    {{hands_on}}
(or restart the computer).

WHAT IS ON THIS DISK

{{layout}}

<time> is the local time of the snapshot: 20261123T0845 is 23 November 2026, 08:45. The tool, its
configuration and this text are refreshed by every backup.

WHAT A RESTORE DOES NOT BRING BACK

{{not_restored}}
""".format(name=name, user=user, device=device, tool=tool, label=LABEL, home=home, tooldir=TOOL_DIR,
           snapshots="%s/%s" % (cfg.pool, cfg.snapshot_dir),
           system="a system with the image " + image if image else "a system booted from a container image",
           same="the same image, " + image if image else "the same image as the old system",
           example=newest or "home.<time>",
           which=("(here from %s, the newest when this text was written)" % newest if newest else
                  "(put the name of one of them in place of home.<time>)"),
           not_restored=("As the last backup found it, with the sizes on the old system then and the reason of each\n"
                         "(the same as data: {tooldir}/differences.json).\n\n".format(tooldir=TOOL_DIR) + "\n".join(not_restored)
                         if not_restored is not None else "The first backup writes it here."),
           hands_off=HANDS_OFF, hands_on=HANDS_ON,
           layout="\n".join("    %-36s %s" % row if row[1] else "    " + row[0] for row in layout))


def marker_text(ctx: Context, luks_uuid: str, btrfs_uuid: str, name: str) -> str:
    return store.dumps({"format": MARKER_FORMAT, "tool": NAME, "target_id": luks_uuid.lower(),
                        "luks_uuid": luks_uuid.lower(), "btrfs_uuid": btrfs_uuid.lower(), "name": name,
                        "hostname": ctx.hostname, "created": stored_time(ctx.now())}).decode()


class Marker(NamedTuple):
    luks_uuid: str   # lower case; `target_id` in the file (E.14)
    btrfs_uuid: str  # lower case
    name: str


def parse_marker(text: Optional[str], where: str) -> Marker:
    """The one reading of the marker file (D6, E.14): `send` and `disk adopt` both act on what this returns, so a
    disk is recognised by the same rule wherever it is about to be written to. A file that is missing, is not a
    marker of the program, has a format this version does not read (as restic and borg refuse an unknown repository
    version), or contradicts itself is refused with a Failure; `where` names the disk in the message."""
    if text is None:
        raise Failure(f"%s has no %s: it is not a {NAME} backup disk" % (where, MARKER))
    try:
        marker: Any = json.loads(text)
    except ValueError:
        marker = None
    if not isinstance(marker, dict) or marker.get("tool") != NAME:
        raise Failure(f"%s of %s is not a {NAME} marker" % (MARKER, where))
    if marker.get("format") != MARKER_FORMAT:
        raise Failure(f"%s of %s has format %r, which this version of {NAME} does not read (it reads %d); use the "
                      "tool on that disk" % (MARKER, where, marker.get("format"), MARKER_FORMAT))
    luks = str(marker.get("target_id") or "").lower()
    if "luks_uuid" in marker and str(marker["luks_uuid"]).lower() != luks:
        raise Failure("%s of %s contradicts itself (target_id %s, luks_uuid %s)"
                      % (MARKER, where, luks or "none", marker["luks_uuid"]))
    return Marker(luks, str(marker.get("btrfs_uuid") or "").lower(), str(marker.get("name") or ""))


def check_marker(text: Optional[str], target: Target, filesystem_uuid: str) -> None:
    """Raise Failure unless `text` (the marker file of the mounted disk) and the UUID of the mounted file system
    both say that this is the disk that was enrolled as `target`."""
    who = "%s (LUKS %s)" % (target.name, target.luks_uuid)
    found = parse_marker(text, "the disk opened for " + who)
    if found.luks_uuid != target.luks_uuid.lower():
        raise Failure("the marker of the disk opened for %s names another disk (%s)" % (who, found.luks_uuid or "none"))
    if found.btrfs_uuid != target.btrfs_uuid.lower() or filesystem_uuid.lower() != target.btrfs_uuid.lower():
        raise Failure("the file system of the disk opened for %s is not the one enrolled (enrolled %s, marker %s, "
                      "mounted %s)" % (who, target.btrfs_uuid.lower(), found.btrfs_uuid or "none", filesystem_uuid.lower() or "none"))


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
