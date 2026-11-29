"""The capture bundle: system state outside the snapshotted subvolumes (spec 5.4, E.1, E.2)."""
from __future__ import annotations

import argparse
import dataclasses
import hashlib
import json
import logging
import os
import re
import shutil
import sys
from typing import Any, Dict, List, Optional, Tuple

from . import __version__
from . import bundle as names
from .context import Context, resolve_user, selinux_enabled
from .differences import SMARTSNAP_KEYS, differences_json, measure
from .errors import EXIT_OK, Failure
from .files import fsync_dir, write_new
from .parsers import (PasswdEntry, image_name, nested_subvolumes, parse_bluetoothctl_list, parse_config_diff,
                      parse_lsattr_nocow, parse_passwd, parse_rpm_ostree_status, parse_semanage_export,
                      parse_subvolume_list)
from .runner import tail

log = logging.getLogger("smartsnap")

BUNDLE_FORMAT = 1

# Excluded from etc.tar: the key files for backup disks are meant to be lost
# together with the system disk (spec D5, appendix B) and have no use in a backup.
ETC_TAR_EXCLUDES = ("etc/" + SMARTSNAP_KEYS,)
# The attributes of an /etc entry that tar keeps: owner by number, SELinux label, ACLs, every xattr. Shared with the
# restore of /etc (7.6), which takes its fresh reference and extracts files with the same flags.
ETC_TAR_ATTRIBUTES = ("--numeric-owner", "--selinux", "--acls", "--xattrs", "--xattrs-include=*")
# A stream that changes only when /etc does (E.1): posix format without atime and ctime, sorted by name.
ETC_TAR_STABLE = ("--format=posix", "--sort=name", "--pax-option=delete=atime,delete=ctime")


@dataclasses.dataclass
class Bundle:
    files: Dict[str, bytes]
    warnings: List[str]
    image: Optional[str] = None  # the name of the booted image (`parsers.image_name`), for the README (E.22)


def _jdump(obj: Any) -> bytes:
    return (json.dumps(obj, indent=2, sort_keys=True) + "\n").encode()


DMI_FIELDS = ("sys_vendor", "board_name", "product_name", "product_uuid")


def machine_identity(ctx: Context, warnings: List[str]) -> Dict[str, Any]:
    """What tells this machine from another: the DMI fields and the Bluetooth adapter addresses (`machine.json`,
    5.4); B7 compares them with the backup's (7.5)."""
    def dmi(field: str) -> Optional[str]:
        val = ctx.host.read_text("/sys/class/dmi/id/" + field, soft=True)
        if val is None:
            warnings.append("DMI field %s not readable" % field)
            return None
        return val.strip()

    bluetooth: List[str] = []
    entries = ctx.host.listdir("/var/lib/bluetooth")
    if entries is not None:
        bluetooth = sorted(e.upper() for e in entries if re.fullmatch(r"[0-9A-Fa-f]{2}(:[0-9A-Fa-f]{2}){5}", e))
    else:
        res = ctx.runner.run(["bluetoothctl", "list"], check=False)
        if res.returncode == 0:
            bluetooth = parse_bluetoothctl_list(res.stdout)
        else:
            warnings.append("Bluetooth adapter addresses not available")
    identity: Dict[str, Any] = {f: dmi(f) for f in DMI_FIELDS}
    identity["bluetooth_adapters"] = bluetooth
    return identity


def _collect_machine(ctx: Context, user: PasswdEntry, warnings: List[str]) -> Dict[str, Any]:
    return dict({"hostname": ctx.hostname}, **machine_identity(ctx, warnings),
                user={"name": user.name, "uid": user.uid, "gid": user.gid, "home": user.home})


def _flatpak_list(ctx: Context, scope: str, user: PasswdEntry) -> Optional[bytes]:
    cols = "--columns=application,origin,branch"
    cmd = ["flatpak", "list", "--%s" % scope, "--app", cols]
    if scope == "user" and ctx.euid == 0:
        # flatpak finds the user installation through HOME and XDG_DATA_HOME. A wrong HOME does not fail:
        # the list comes back empty with exit status 0, and a restore would reinstall nothing. So the
        # environment is set explicitly instead of relying on what runuser or the caller leave in it.
        cmd = (["runuser", "-u", user.name, "--", "env", "-u", "XDG_DATA_HOME", "-u", "XDG_CONFIG_HOME",
                "HOME=" + user.home] + cmd)
    res = ctx.runner.run(cmd, check=False)
    if res.returncode != 0:
        return None
    return res.stdout.encode()


def collect_subvolumes(ctx: Context, warnings: List[str]) -> List[Dict[str, Any]]:
    res = ctx.runner.run(["btrfs", "subvolume", "list", ctx.cfg.pool])
    out = []
    for parent, sv in nested_subvolumes(parse_subvolume_list(res.stdout), ctx.cfg.subvolumes):
        full = os.path.join(ctx.cfg.pool, sv.path)
        attr = ctx.runner.run(["lsattr", "-d", full], check=False)
        nocow = parse_lsattr_nocow(attr.stdout) if attr.returncode == 0 else False
        if attr.returncode != 0:
            warnings.append("lsattr failed for %s; no-CoW flag recorded as false" % sv.path)
        try:
            uid, gid, mode = ctx.host.stat_owner(full)
        except OSError as exc:
            raise Failure("cannot stat nested subvolume %s: %s" % (full, exc))
        out.append({
            "subvolume": parent,
            "path": sv.path[len(parent) + 1:],
            "id": sv.id,
            "nocow": nocow,
            "uid": uid,
            "gid": gid,
            "mode": mode,
        })
    return sorted(out, key=lambda e: (e["subvolume"], e["path"]))


def etc_tar_command(root: str = "/") -> List[str]:
    """The command that writes /etc as a tar stream to stdout.

    The stream must not change unless /etc does, otherwise the bundle of a snapshot is never "unchanged":
    pax headers would carry atime and ctime, which move when a file is merely read (relatime) or its
    metadata is touched, and the directory order is that of the filesystem. Hence posix format with
    atime and ctime removed, and entries sorted by name. mtime, owner, mode, SELinux label, ACLs and
    other xattrs stay.
    """
    cmd = ["tar", *ETC_TAR_ATTRIBUTES, *ETC_TAR_STABLE]
    cmd += ["--exclude=%s" % e for e in ETC_TAR_EXCLUDES]
    cmd += ["-C", root, "-c", "-f", "-", "etc"]
    return cmd


def image_default_sums(ctx: Context, paths: List[str]) -> Dict[str, str]:
    """The image's default of each modified entry of /etc (`/usr/etc/<path>`), as the restore compares it with the
    default of the image it runs on (7.6, "Newer image"): sha256 of a file, `link:<target>` of a symlink; a
    directory or a missing default is left out."""
    out = {}
    for p in paths:
        full = ctx.host.path("/usr/etc/" + p)
        if os.path.islink(full):
            out[p] = "link:" + os.readlink(full)
        elif os.path.isfile(full):
            with open(full, "rb") as fh:
                out[p] = hashlib.sha256(fh.read()).hexdigest()
    return out


def collect_bundle(ctx: Context) -> Bundle:
    """Gather everything of spec 5.4 in memory. Only read-only commands are run."""
    warnings: List[str] = []
    files: Dict[str, bytes] = {}

    etc_passwd_text = ctx.host.read_text("/etc/passwd")
    if etc_passwd_text is None:
        raise Failure("/etc/passwd not found")
    user = resolve_user(ctx, parse_passwd(etc_passwd_text))

    # /etc as a tar stream. Exit status 1 only means a file changed while read.
    res = ctx.runner.run(etc_tar_command(ctx.host.root), check=False, text=False)
    if res.returncode not in (0, 1):
        raise Failure("tar of /etc failed (exit %d): %s" % (res.returncode, tail(res.stderr)))
    if res.returncode == 1:
        warnings.append("tar: some /etc files changed while being read")
    files[names.ETC_TAR] = res.stdout

    res = ctx.runner.run(["ostree", "admin", "config-diff"])
    diff = parse_config_diff(res.stdout)  # validate the format before storing it
    files[names.ETC_DIFF] = res.stdout.encode()
    files[names.USR_ETC_SUMS] = _jdump(image_default_sums(ctx, [e.path for e in diff if e.flag == "M"]))

    res = ctx.runner.run(["rpm-ostree", "status", "--json"])
    booted = parse_rpm_ostree_status(res.stdout)
    files[names.IMAGE] = _jdump(booted)

    res = ctx.runner.run(["rpm-ostree", "kargs"])
    files[names.KARGS] = res.stdout.encode()

    files[names.MACHINE] = _jdump(_collect_machine(ctx, user, warnings))

    # The local changes of SELinux (booleans, file contexts, ...), which live in the policy store that 7.6 does not
    # transfer (E.23); restored by `semanage import` (7.6).
    if selinux_enabled(ctx):
        res = ctx.runner.run(["semanage", "export"], check=False)
        if res.returncode == 0:
            parse_semanage_export(res.stdout)  # validate the format before storing it
            files[names.SELINUX_LOCAL] = res.stdout.encode()
        else:
            warnings.append("semanage export failed (exit %d); the local changes of SELinux are not recorded"
                            % res.returncode)

    for fname, src in ((names.USR_LIB_PASSWD, "/usr/lib/passwd"), (names.USR_LIB_GROUP, "/usr/lib/group"),
                       (names.ETC_PASSWD, "/etc/passwd"), (names.ETC_GROUP, "/etc/group")):
        text = ctx.host.read_text(src)
        if text is None:
            raise Failure("%s not found" % src)
        files[fname] = text.encode()

    for scope, fname in (("system", names.FLATPAK_SYSTEM), ("user", names.FLATPAK_USER)):
        data = _flatpak_list(ctx, scope, user)
        if data is None:
            warnings.append("flatpak %s list not available" % scope)
            data = b""
        files[fname] = data

    # Cross-check: an empty user list next to installed user applications means the list is wrong.
    app_dir = os.path.join(user.home, ".local/share/flatpak/app")
    installed = ctx.host.listdir(app_dir) or []
    if installed and not files[names.FLATPAK_USER].strip():
        warnings.append("the flatpak user list is empty, but %d application(s) are installed under %s; "
                        "the list was not recorded correctly" % (len(installed), app_dir))

    subvolumes = collect_subvolumes(ctx, warnings)
    files[names.SUBVOLUMES] = _jdump(subvolumes)
    files[names.DIFFERENCES] = differences_json(ctx.cfg, subvolumes, measure(ctx, subvolumes))

    for fname, src in ((names.FSTAB, "/etc/fstab"), (names.CRYPTTAB, "/etc/crypttab")):
        text = ctx.host.read_text(src, soft=True)
        if text is None:
            warnings.append("%s not readable or missing; not recorded" % src)
        else:
            files[fname] = text.encode()

    manifest = {
        "format": BUNDLE_FORMAT,
        "smartsnap_version": __version__,
        "created": ctx.now().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "hostname": ctx.hostname,
        "warnings": warnings,
        "files": {n: {"size": len(b), "sha256": hashlib.sha256(b).hexdigest()} for n, b in sorted(files.items())},
    }
    files[names.MANIFEST] = _jdump(manifest)
    return Bundle(files, warnings, image_name(booted["reference"]))


def bundle_unchanged(bundle: Bundle, bundle_dir: str) -> bool:
    """True if bundle_dir already holds the same files (by the sha256 list of its manifest).

    The manifest's own timestamp and warnings are ignored: a capture that finds nothing new must leave `home`
    unchanged, so that 49 MiB of `etc.tar` do not become new extents held by the snapshot (E.8).
    """
    try:
        with open(os.path.join(bundle_dir, names.MANIFEST), "rb") as fh:
            old = json.load(fh)
        new = json.loads(bundle.files[names.MANIFEST])
        if old.get("format") != new.get("format") or old.get("files") != new.get("files"):
            return False
        for name, info in new["files"].items():
            if os.path.getsize(os.path.join(bundle_dir, name)) != info["size"]:
                return False
    except (OSError, ValueError, KeyError, TypeError):
        return False
    return True


def _old_sums(bundle_dir: str) -> Dict[str, str]:
    """{name: sha256} of the files of the bundle in place, from its manifest; empty when there is none."""
    try:
        with open(os.path.join(bundle_dir, names.MANIFEST), "rb") as fh:
            return {n: i["sha256"] for n, i in json.load(fh)["files"].items()}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}


def write_bundle(bundle: Bundle, bundle_dir: str, *, dry_run: bool = False) -> bool:
    """Replace bundle_dir with the new content; return False if it was already identical.

    The old bundle stays until the new one is complete. A file whose content did not change is a hard link to the old
    one, not written again: the sizes of the list of differences change with every capture (E.23), and `etc.tar`
    must not become new extents for that (E.8)."""
    if dry_run:
        log.info("dry-run, would write %d files to %s", len(bundle.files), bundle_dir)
        return True
    if bundle_unchanged(bundle, bundle_dir):
        log.info("capture bundle unchanged, nothing written")
        return False
    parent = os.path.dirname(bundle_dir.rstrip("/"))
    if not os.path.isdir(parent):
        os.makedirs(parent, mode=0o700)
        os.chmod(parent, 0o700)  # only a directory created here; an existing parent (e.g. /tmp) is never touched
    new, old = bundle_dir + ".new", bundle_dir + ".old"
    for stale in (new, old):  # leftovers of an interrupted run; ordinary directories only
        if os.path.islink(stale):
            raise Failure("refusing to remove symlink %s" % stale)
        if os.path.isdir(stale):
            shutil.rmtree(stale)
    os.mkdir(new, 0o700)
    kept = _old_sums(bundle_dir)
    for name, data in bundle.files.items():
        if kept.get(name) == hashlib.sha256(data).hexdigest() and os.path.isfile(os.path.join(bundle_dir, name)):
            os.link(os.path.join(bundle_dir, name), os.path.join(new, name))
        else:
            write_new(os.path.join(new, name), data, 0o600)
    if os.path.isdir(bundle_dir):
        os.rename(bundle_dir, old)
    os.rename(new, bundle_dir)
    fsync_dir(bundle_dir)
    fsync_dir(parent)  # the renames themselves
    shutil.rmtree(old, ignore_errors=True)
    return True


def capture_bundle(ctx: Context, bundle_dir: str) -> Tuple[Bundle, bool]:
    """Collect the bundle and write it (unless dry-run or unchanged); returns it and whether it was written."""
    bundle = collect_bundle(ctx)
    return bundle, write_bundle(bundle, bundle_dir, dry_run=ctx.runner.dry_run)


def cmd_capture(ctx: Context, args: argparse.Namespace) -> int:
    bundle, written = capture_bundle(ctx, args.bundle_dir)
    for name, data in sorted(bundle.files.items()):
        print("%-18s %10d bytes" % (name, len(data)))
    for w in bundle.warnings:
        print("warning: %s" % w, file=sys.stderr)
    if ctx.runner.dry_run:
        verb = "would write"
    else:
        verb = "wrote" if written else "unchanged, kept"
    print("%s capture bundle: %s (%d files, %d warnings)" % (verb, args.bundle_dir, len(bundle.files), len(bundle.warnings)))
    return EXIT_OK
