"""`savepoint create | list | remove` (spec 5.9, D9, E.18): the only history the mirror keeps.

A savepoint is a btrbk snapshot of every subvolume with the `snapshot_name` `<subvolume>-savepoint`, taken on the
user's request and kept by btrbk on both sides until the user removes it. Its name is its timestamp. `remove` is
the one command that deletes a subvolume (section 8, Q19): the copies on this machine at once, those on a disk at
that disk's next `send`.
"""
from __future__ import annotations

import argparse
import os
import sys
from typing import Any, Dict, List, Optional

from . import NAME
from . import home_manifest as manifest, store
from .blockdev import luks_devices
from .context import Context
from .errors import EXIT_OK, Declined, Failure, ProgramError, UsageError, VerificationError
from .files import atomic_write
from .parsers import parse_btrfs_du
from .render import BTRBK_CONF, SAVEPOINT_GROUP
from .snapshot import btrbk, capture_now, require_btrbk_conf
from .snapshots import LABELS_FORMAT, SAVEPOINT, SAVEPOINTS_PATH, Snapshot, local_snapshots, read_labels
from .state import STATE_PATH, load_state, update_state
from .text import columns, human_size, shown_time
from .ui import confirm

MAX_LABEL = 200


def local_savepoints(ctx: Context) -> List[Snapshot]:
    return sorted((s for s in local_snapshots(ctx) if s.kind == SAVEPOINT), key=lambda s: s.key)


def write_labels(ctx: Context, labels: Dict[str, str]) -> None:
    path = ctx.host.path(SAVEPOINTS_PATH)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    atomic_write(path, store.dumps({"format": LABELS_FORMAT, "savepoints": labels}), 0o644)


def _check_label(label: str) -> None:
    if len(label) > MAX_LABEL or any(ord(c) < 32 for c in label):
        raise Failure("a label is one line of at most %d characters" % MAX_LABEL)


def cmd_savepoint_create(ctx: Context, args: argparse.Namespace) -> int:
    require_btrbk_conf(ctx)
    label = args.label or ""
    _check_label(label)
    if ctx.runner.dry_run:
        print(f"this would run: {NAME} capture; btrbk -c %s --preserve snapshot %s" % (BTRBK_CONF, SAVEPOINT_GROUP))
        print("dry run: nothing was changed")
        return EXIT_OK
    before = {s.stamp for s in local_savepoints(ctx)}
    capture_now(ctx)
    # `--preserve`: without it `btrbk snapshot` also reads the targets and fails (exit 10, after taking the snapshot)
    # when the disk is not mounted, which is the normal case here; with it btrbk skips them (source read, E.18).
    btrbk(ctx, "snapshot", SAVEPOINT_GROUP, options=("--preserve",))
    new = sorted({s.stamp for s in local_savepoints(ctx)} - before)
    if not new:
        raise VerificationError("btrbk finished, but no new savepoint is in %s" % os.path.join(ctx.cfg.pool, ctx.cfg.snapshot_dir))
    name = new[-1]
    if manifest.SUBVOLUME in ctx.cfg.subvolumes:  # the check of a restore without the tool (ADR-0088, E.22)
        snapshot = os.path.join(ctx.cfg.pool, ctx.cfg.snapshot_dir, manifest.snapshot_name(name))
        print(f"listing every file of %s with standard tools, for a check without {NAME} (this reads all of it)"
              % snapshot)
        manifest.make(ctx, snapshot, os.path.join(manifest.LOCAL_DIR, manifest.file_name(name)))
    if label:
        labels = read_labels(ctx, SAVEPOINTS_PATH)
        labels[name] = label
        write_labels(ctx, labels)
    print("savepoint %s%s taken; it goes to the backup disk with the next send, and stays until "
          f"`sudo {NAME} savepoint remove %s`" % (name, ' "%s"' % label if label else "", name))
    return EXIT_OK


def _disk_savepoints(ctx: Context) -> Dict[str, List[str]]:
    """{savepoint name: names of the disks that had it after their last send}, from `state.json`."""
    state = load_state(ctx.host.path(STATE_PATH))
    found: Dict[str, List[str]] = {}
    for t in ctx.cfg.targets:
        entry = state["targets"].get(t.luks_uuid, {})
        gone = entry.get("savepoints_to_remove", [])
        for name in entry.get("savepoints", []):
            if name not in gone:
                found.setdefault(name, []).append(t.name)
    return found


def savepoint_rows(ctx: Context) -> List[Dict[str, Any]]:
    local: Dict[str, List[Snapshot]] = {}
    for s in local_savepoints(ctx):
        local.setdefault(s.stamp, []).append(s)
    disks = _disk_savepoints(ctx)
    labels = read_labels(ctx, SAVEPOINTS_PATH)
    rows = []
    for name in sorted(set(local) | set(disks)):
        snaps = local.get(name, [])
        rows.append({"name": name, "label": labels.get(name),
                     "date": shown_time(snaps[0].taken) if snaps else None,
                     "subvolumes": sorted(s.subvolume for s in snaps), "local": bool(snaps), "disks": disks.get(name, [])})
    return rows


def table(rows: List[Dict[str, Any]]) -> List[str]:
    """The lines of `savepoint list` for these rows; `savepoint remove` shows the same when it needs a name."""
    wheres = [", ".join((["this machine"] if r["local"] else []) + r["disks"]) or "-" for r in rows]
    return columns([("NAME", "DATE", "WHERE", "LABEL")] +
                   [(r["name"], r["date"] or "-", where, r["label"] or "") for r, where in zip(rows, wheres)])


def cmd_savepoint_list(ctx: Context, args: argparse.Namespace) -> int:
    rows = savepoint_rows(ctx)
    if not rows:
        print(f"no savepoints; take one with `sudo {NAME} savepoint create \"why\"`")
        return EXIT_OK
    print("\n".join(table(rows)))
    return EXIT_OK


def _remove_command(name: str) -> str:
    return f"sudo {NAME} savepoint remove %s" % name


def _pick(problem: str, rows: List[Dict[str, Any]], name: Optional[str] = None) -> UsageError:
    """A usage error that shows the savepoints and ends with the command to type (section 8)."""
    if not rows:
        return UsageError("%s; there are no savepoints" % problem)
    return UsageError("\n".join([problem + ":"] + ["  " + line for line in table(rows)]
                                + ["%s: %s" % ("did you mean" if name else "for example",
                                               _remove_command(name or rows[-1]["name"]))]))


def resolve_remove(ctx: Context, args: argparse.Namespace) -> str:
    """The name of the savepoint that `savepoint remove` was given (5.9): its stamp, or a label that only it has.
    Reads only, so that `main` runs it before the preflight (E.4) and a mistake is answered without root. Sets and
    returns `args.savepoint`; `--confirm` must name the same savepoint."""
    if getattr(args, "savepoint", None):
        return args.savepoint
    rows = savepoint_rows(ctx)
    words = list(args.name)
    if not words:
        raise _pick("name the savepoint to remove", rows)
    if len(words) > 1:
        named = [r for r in rows if r["name"] in words]
        raise _pick("one savepoint at a time, by its NAME", rows, named[0]["name"] if len(named) == 1 else None)
    word = words[0]
    found = [r for r in rows if r["name"] == word] or [r for r in rows if r["label"] == word]
    if not found:
        raise Failure(f"there is no savepoint %s; `{NAME} savepoint list` shows them" % word)
    if len(found) > 1:
        raise _pick("%d savepoints have the label %s; name one by its NAME" % (len(found), word), found)
    row = found[0]
    if args.confirm is not None and args.confirm not in (row["name"], row["label"]):
        raise UsageError("--confirm %s does not name the savepoint %s; nothing was changed"
                         % (args.confirm, row["name"]))
    args.savepoint = row["name"]
    return args.savepoint


def exclusive_bytes(ctx: Context, path: str) -> int:
    """What deleting this subvolume frees on its file system (5.8): the exclusive part, from `btrfs filesystem du`."""
    return parse_btrfs_du(ctx.runner.run(["btrfs", "filesystem", "du", "-s", "--raw", path],
                                         what="measuring %s" % path).stdout)


def _frees(ctx: Context, snaps: List[Snapshot]) -> str:
    try:
        return human_size(sum(exclusive_bytes(ctx, s.path) for s in snaps))
    except ProgramError:
        return "an unknown amount"  # the size is information, not a reason to refuse


def cmd_savepoint_remove(ctx: Context, args: argparse.Namespace) -> int:
    name = resolve_remove(ctx, args)
    snaps = [s for s in local_savepoints(ctx) if s.stamp == name]
    disks = _disk_savepoints(ctx).get(name, [])
    label = read_labels(ctx, SAVEPOINTS_PATH).get(name)
    print("savepoint %s%s" % (name, ' "%s"' % label if label else ""))
    if snaps:
        print("  on this machine: %s (%s); removing it frees %s here"
              % (", ".join(s.path for s in snaps), shown_time(snaps[0].taken), _frees(ctx, snaps)))
    for d in disks:
        print("  on the backup disk %s: removed at its next send" % d)
    if ctx.runner.dry_run:
        print("dry run: nothing was changed")
        return EXIT_OK
    # Deliberately no --yes: this is the one command that deletes a subvolume (section 8). --confirm names it again.
    if args.confirm is None and not confirm("Remove savepoint %s? What only it holds is gone for good" % name):
        how = "" if sys.stdin and sys.stdin.isatty() else "; without a terminal, pass --confirm %s" % name
        raise Declined("not confirmed%s; nothing was changed" % how)
    for s in snaps:
        ctx.runner.run(["btrfs", "subvolume", "delete", s.path], mutating=True)

    def mutate(state: Dict[str, Any]) -> None:
        for t in ctx.cfg.targets:  # every enrolled disk, also one that never had it: `send` skips what is not there
            entry = state["targets"].setdefault(t.luks_uuid, {})
            pending = entry.setdefault("savepoints_to_remove", [])
            if name not in pending:
                pending.append(name)
    update_state(ctx.host.path(STATE_PATH), mutate)
    manifest.remove_local(ctx, name)
    labels = read_labels(ctx, SAVEPOINTS_PATH)
    if labels.pop(name, None) is not None:
        write_labels(ctx, labels)
    print("removed savepoint %s from this machine" % name)
    present = luks_devices(ctx)
    for t in ctx.cfg.targets:
        if t.luks_uuid.lower() in present:
            print(f"%s is connected: run `sudo {NAME} send` to remove its copy now" % t.name)
    return EXIT_OK
