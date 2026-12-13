"""Phase B of `restore system`: the steps of `home`, B1, B2, B4 and B5 (7.4, E.21)."""
from __future__ import annotations

import glob
import os
from typing import Any, Dict, List

from . import NAME
from .text import human_size, shown_day
from . import transfer
from . import bundle as names
from .bundle import Bundle
from .context import Context, is_subvolume, selinux_enabled, shortage, subvolume_info, tree_bytes
from .errors import PreconditionError, VerificationError
from .files import atomic_write
from .parsers import parse_passwd
from .progress import Progress, Step, exchange_step
from .receive import begin_receive, clear_unfinished, unfinished_size
from .snapshots import SUBVOLUME_MOUNTS, Snapshot, resolve_path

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
