"""B7: `var` of the backup, whole, except the rows of the list of differences (spec 7.5, E.21, ADR-0042, ADR-0063).

The backup's `var` snapshot is received from the disk (as B1 receives `home`) and made writable as
`<pool>/var.restored`; the paths of the rules of `var` that hold (E.23) and those the person keeps (`--var-keep`) are
put back from this system's `var` with `cp -a --reflink=auto`; files owned by an id that has another number here get
the number of the same name; then `var.restored` and `var` are exchanged like `home` in B5.
"""
from __future__ import annotations

import dataclasses
import glob
import os
from typing import Any, Dict, List, Optional, Set, Tuple

from . import transfer
from .activity import activity
from .bundle import Bundle
from . import bundle as names
from .capture import DMI_FIELDS, machine_identity
from .context import tree_bytes, Context, fs_usage, short_text, subvolume_info
from .differences import VAR_RULES, holds, var_never
from .errors import PreconditionError
from .fstree import compare_trees
from .parsers import parse_group, parse_passwd
from .progress import Progress, Step, exchange_step
from .receive import begin_receive, clear_unfinished, unfinished_size
from .text import human_size

KEEP = "keep"
RECEIVE_STEP, COPY_STEP, STEP = "B7.receive", "B7.copy", "B7"
SWITCHES = "var_switches"  # in the state: {path: "keep"} of --var-keep, once the plan was confirmed
CHOWN_BATCH = 200
FLATPAK = "lib/flatpak"


@dataclasses.dataclass
class VarPlan:
    source: str                          # the backup's var snapshot on the disk
    size: Optional[int]                  # bytes of it (`du -sb`), None in a dry run of a later run
    free: Optional[int]                  # bytes free on the pool
    rows: List[Tuple[str, str]]          # (path, the rule): this system's version is put back
    kept: List[str]                      # --var-keep: this system's version, the person's
    ids: "IdMap"
    owners: Dict[Tuple[str, int], int]   # ("uid" or "gid", number): entries of the backup's var
    unfinished: Optional[int] = None     # bytes of this restore's own unfinished receive, deleted first (ADR-0129)

    def problems(self) -> List[str]:
        line = short_text("the backup's var", self.size, self.free, "the pool")
        return [line] if line else []


# --- the decision -------------------------------------------------------------------------------------------

def same_machine(recorded: Dict[str, Any], current: Dict[str, Any]) -> bool:
    """7.5: the DMI fields that both systems know are equal (at least one), and every Bluetooth adapter of the
    backup is here."""
    known = [f for f in DMI_FIELDS if recorded.get(f) and current.get(f)]
    adapters = set(recorded.get("bluetooth_adapters") or []) <= set(current.get("bluetooth_adapters") or [])
    return bool(known) and all(recorded[f] == current[f] for f in known) and adapters


def same_machine_evidence(recorded: Dict[str, Any], current: Dict[str, Any]) -> List[str]:
    """What `same_machine` rests on, as the template shows it (ADR-0061): each DMI field both systems know, equal
    or not, and the Bluetooth adapters of the backup that are here or missing."""
    out = []
    for f in DMI_FIELDS:
        a, b = recorded.get(f), current.get(f)
        if a and b:
            out.append("%s: %s" % (f, "the same" if a == b else "%s here, %s in the backup" % (b, a)))
    old = recorded.get("bluetooth_adapters") or []
    gone = sorted(set(old) - set(current.get("bluetooth_adapters") or []))
    if old:
        out.append("Bluetooth adapters of the backup: %s" % ("missing here: " + ", ".join(gone) if gone else "all here"))
    if not any(recorded.get(f) and current.get(f) for f in DMI_FIELDS):
        out.append("no DMI field is known on both systems")
    return out


KEEP_IDENTITY, NEW_IDENTITY = "backup", "new"
IDENTITY = "identity"  # in the state: {"answer": backup|new, "default": ...}, present once it was confirmed
IDENTITY_FILES = ("/etc/machine-id, /etc/hostname, the ssh host keys; in var: the secret of NetworkManager, the drift "
                  "of the clock, Bluetooth pairings, fingerprints, Thunderbolt devices")


class Identity:
    """The item of the template for the identity of the computer (ADR-0061): `answer` is `backup` (keep the
    identity of the backed-up computer, the rules with `unless: same machine` do not hold) or `new`."""

    def __init__(self, default: str, evidence: List[str], answer: Optional[str] = None) -> None:
        self.default, self.evidence = default, evidence
        self.answer = answer or default

    @property
    def same_machine(self) -> bool:
        return self.answer == KEEP_IDENTITY

    def switch(self) -> None:
        self.answer = NEW_IDENTITY if self.answer == KEEP_IDENTITY else KEEP_IDENTITY

    def lines(self, number: str) -> List[str]:
        what = ("keep the identity of the backed-up computer" if self.same_machine
                else "give this computer an identity of its own")
        note = " (switched)" if self.answer != self.default else ""
        pad = " " * len(number)
        return (["%s %-6s the identity of this computer: %s%s" % (number, self.answer, what, note),
                 "%s        default %s, because: %s" % (pad, self.default, "; ".join(self.evidence)),
                 "%s        backup: this is the computer of the backup, or that one is gone for good (it moved here)" % pad,
                 "%s        new: that computer is still in use (this is a copy), or you are not sure; two computers "
                 "with one identity confuse ssh clients and the network" % pad,
                 "%s        it covers %s" % (pad, IDENTITY_FILES)])


def identity(ctx: Context, bundle: Bundle, answer: Optional[str]) -> Identity:
    """The item with its default from `same_machine`, and the answer when one was given (stored or a flag)."""
    recorded, current = bundle.read_json(names.MACHINE), machine_identity(ctx, [])
    default = KEEP_IDENTITY if same_machine(recorded, current) else NEW_IDENTITY
    return Identity(default, same_machine_evidence(recorded, current), answer)


def save_identity(progress: Progress, item: Identity) -> None:
    progress.state[IDENTITY] = {"answer": item.answer, "default": item.default}
    progress.save()


def never_reason(path: str, same: bool = False) -> Optional[str]:
    """Why a path is refused (7.5 "never taken"): a path of a rule of `var` that holds (E.23), one under it, or one
    that holds it; `same`: the identity of the backup is kept (ADR-0061)."""
    if not path or path.startswith("/") or ".." in path.split("/") or path in (".",):
        return "not a directory below /var"
    for n in var_never(same):
        if path == n or path.startswith(n + "/") or n.startswith(path + "/"):
            return "%s is never taken (7.5)" % n
    return None


def normalize(path: str) -> str:
    p = path.strip().rstrip("/")
    for prefix in ("/var/", "var/"):
        if p.startswith(prefix):
            p = p[len(prefix):]
    return p.lstrip("/")


class IdMap:
    """The numbers of the backup's accounts against this system's, by name (7.5 "Ownership")."""

    def __init__(self, old: Dict[str, Dict[int, str]], new: Dict[str, Dict[str, int]]) -> None:
        self.old, self.new = old, new

    def target(self, kind: str, number: int) -> int:
        """The number a file owned by `number` gets here; unchanged when the backup has no name for it."""
        name = self.old[kind].get(number)
        if name is None:
            return number
        return self.new[kind].get(name, number)

    def lost(self, kind: str, number: int) -> Optional[str]:
        name = self.old[kind].get(number)
        if name is None or name in self.new[kind]:
            return None
        return "%s %s (%d)" % ("user" if kind == "uid" else "group", name, number)

    def shifted(self, owners: Dict[Tuple[str, int], int]) -> List[str]:
        return ["%d entries of %s %s: %d here, was %d" % (count, "user" if kind == "uid" else "group",
                                                          self.old[kind][n], self.target(kind, n), n)
                for (kind, n), count in sorted(owners.items()) if self.target(kind, n) != n]


def id_map(ctx: Context, bundle: Bundle) -> IdMap:
    def by_id(passwd: str, group: str) -> Dict[str, Dict[int, str]]:
        users: Dict[int, str] = {}
        groups: Dict[int, str] = {}
        for text in passwd:
            for e in parse_passwd(text).values():
                users.setdefault(e.uid, e.name)
        for text in group:
            for name, gid in parse_group(text).items():
                groups.setdefault(gid, name)
        return {"uid": users, "gid": groups}

    old = by_id([bundle.read_text(names.ETC_PASSWD), bundle.read_text(names.USR_LIB_PASSWD)],
                [bundle.read_text(names.ETC_GROUP), bundle.read_text(names.USR_LIB_GROUP)])
    here = by_id([ctx.host.read_text(p) or "" for p in ("/etc/passwd", "/usr/lib/passwd")],
                 [ctx.host.read_text(p) or "" for p in ("/etc/group", "/usr/lib/group")])
    return IdMap(old, {k: {name: n for n, name in v.items()} for k, v in here.items()})


def owners(ctx: Context, path: str) -> List[Tuple[int, int, str]]:
    """(uid, gid, path relative to `path`) of every entry below and at `path`, with `find`."""
    out = ctx.runner.run(["find", path, "-printf", "%U %G %P\\0"], what="reading the owners in %s" % path).stdout
    entries = []
    for rec in out.split("\0"):
        if rec:
            uid, gid, rel = rec.split(" ", 2)
            entries.append((int(uid), int(gid), rel))
    return entries


def merge_switches(progress: Progress, keep: Optional[List[str]]) -> Dict[str, str]:
    """`--var-keep` of this run over the answers of earlier runs (`var_switches`); saved only with `save_switches`."""
    switches: Dict[str, str] = dict(progress.state.get(SWITCHES) or {})
    for p in keep or []:
        switches[normalize(p)] = KEEP
    return switches


def save_switches(progress: Progress, plan: VarPlan) -> None:
    progress.state[SWITCHES] = {p: KEEP for p in plan.kept}
    progress.save()


def row_paths(trees: List[str], same: bool) -> List[Tuple[str, str]]:
    """(path, rule) of every rule of `var` that holds, its patterns expanded in each of `trees` (host paths): the
    paths that exist in one of them."""
    out: Dict[str, str] = {}
    for rule in VAR_RULES:
        if not holds(rule, same):
            continue
        for pattern in rule.patterns:
            for tree in trees:
                for found in glob.glob(os.path.join(glob.escape(tree), pattern)):
                    out.setdefault(os.path.relpath(found, tree), rule.name)
    return sorted(out.items())


def build_plan(ctx: Context, bundle: Bundle, source: str, switches: Dict[str, str], same: bool,
               measure: bool = True, progress: Optional[Progress] = None) -> VarPlan:
    """The plan of 7.5 for the backup's `var` at `source`; `same`: the answer of the identity of the computer.
    `measure`: the size and the owners of the backup's var (a walk of the disk), not needed to finish a copy."""
    live = os.path.join(ctx.cfg.pool, "var")
    for path in sorted(switches):
        why = never_reason(path, same)
        if why and why.startswith("not a"):
            raise PreconditionError("--var-keep %s: %s" % (path, why))
        if why:
            raise PreconditionError("--var-keep %s: this system's is kept anyway, by a rule of the list (%s)"
                                    % (path, why))
        if not (os.path.lexists(ctx.host.path(os.path.join(source, path)))
                or os.path.lexists(ctx.host.path(os.path.join(live, path)))):
            raise PreconditionError("--var-keep %s: neither the backup's var nor this one has it" % path)
    ids = id_map(ctx, bundle)
    size, counts = None, {}
    if measure:
        recorded = (progress.state.get("space") or {}) if progress is not None else {}  # measured once (ADR-0132)
        size = recorded["var"] if "var" in recorded else tree_bytes(ctx, source, "measuring var of the backup")
        for uid, gid, _ in owners(ctx, source):
            for key in (("uid", uid), ("gid", gid)):
                if key[1] in ids.old[key[0]]:
                    counts[key] = counts.get(key, 0) + 1
    rows = row_paths([ctx.host.path(source), ctx.host.path(live)], same)
    left = unfinished_size(ctx, progress, _received(ctx, source)) if progress is not None and measure else None
    free = fs_usage(ctx, ctx.cfg.pool).get("free_bytes")
    return VarPlan(source, size, None if free is None else free + (left or 0), rows, sorted(switches), ids, counts, left)


def format_plan(plan: VarPlan) -> List[str]:
    """The lines of B7 (7.5)."""
    lines = ["the backup's var, whole%s, except what this system keeps:" % (
        " (%s)" % human_size(plan.size) if plan.size is not None else "")]
    by_rule: Dict[str, List[str]] = {}
    for path, rule in plan.rows:
        by_rule.setdefault(rule, []).append(path)
    lines += ["  %s: %s" % (rule, ", ".join(paths)) for rule, paths in by_rule.items()]
    if plan.kept:
        lines.append("  kept by --var-keep: %s" % ", ".join(plan.kept))
    lines += plan.ids.shifted(plan.owners)
    lost = sorted({plan.ids.lost(k, n) for (k, n) in plan.owners if plan.ids.lost(k, n)})
    if lost:
        lines.append("entries of accounts that do not exist here keep their numbers: %s" % ", ".join(lost))
    if plan.unfinished is not None:
        lines.append("the unfinished receive of an earlier run (%s) is deleted first" % human_size(plan.unfinished))
    lines.append("free on the pool: %s" % (human_size(plan.free) if plan.free is not None else "unknown"))
    lines += ["stops: " + p for p in plan.problems()]
    return lines


# --- the steps ----------------------------------------------------------------------------------------------

def _received(ctx: Context, source: str) -> str:
    return os.path.join(ctx.cfg.pool, ctx.cfg.snapshot_dir, os.path.basename(source))


def receive_step(ctx: Context, progress: Progress, plan: VarPlan) -> Step:
    """B7, the receive: the backup's var snapshot received into the snapshot directory of the pool (as B1)."""
    snapdir = os.path.join(ctx.cfg.pool, ctx.cfg.snapshot_dir)
    received = _received(ctx, plan.source)

    def lines() -> List[str]:
        return ["receive %s into %s/ (btrfs send | btrfs receive)" % (plan.source, snapdir)] + format_plan(plan)

    def apply() -> Dict[str, Any]:
        ctx.runner.run(["mkdir", "-p", snapdir], mutating=True)
        aside = clear_unfinished(ctx, progress, received)  # an interrupted receive leaves a subvolume without it
        begin_receive(progress, received)
        with transfer.watch("B7 receiving var", plan.size):
            ctx.runner.pipe(["btrfs", "send", plan.source], ["btrfs", "receive", snapdir], mutating=True,
                            writes=ctx.cfg.pool)
        return {"subvolume": received, "interrupted_moved_to": aside}

    def verify() -> bool:
        info = subvolume_info(ctx.runner, received)
        return bool(info) and info.get("Received UUID", "-") != "-"

    return Step(RECEIVE_STEP, lines, apply, verify)


def copy_step(ctx: Context, plan: VarPlan) -> Step:
    """B7, the copy: a writable snapshot of the received var as `var.restored`, the rows and the kept paths put
    back from this system's var, then the shifted ids remapped by name."""
    pool = ctx.cfg.pool
    live, restored, received = os.path.join(pool, "var"), os.path.join(pool, "var.restored"), _received(ctx, plan.source)
    back = [p for p, _ in plan.rows] + plan.kept
    found: List[str] = []  # what the last verify found not as it should be

    def lines() -> List[str]:
        return ["a writable copy of it as %s, with this system's version of what it keeps" % restored]

    def apply() -> Dict[str, Any]:
        if subvolume_info(ctx.runner, restored) is None:
            ctx.runner.run(["btrfs", "subvolume", "snapshot", received, restored], mutating=True)
        for path in back:
            dst, src = os.path.join(restored, path), os.path.join(live, path)
            if os.path.lexists(ctx.host.path(dst)):
                ctx.runner.run(["rm", "-rf", "--one-file-system", dst], mutating=True)
            if os.path.lexists(ctx.host.path(src)):
                ctx.runner.run(["mkdir", "-p", os.path.dirname(dst)], mutating=True)
                ctx.runner.run(["cp", "-a", "--reflink=auto", "--no-target-directory", src, dst], mutating=True,
                               what="copying %s of this system" % path, writes=ctx.cfg.pool)
        remapped = _remap(ctx, plan.ids, restored, set(back))
        flatpak = FLATPAK not in back and os.path.isdir(ctx.host.path(os.path.join(received, FLATPAK)))
        return {"kept": back, "remapped": remapped, "flatpak_from_backup": flatpak}

    def verify() -> bool:
        found[:] = []
        info, src = subvolume_info(ctx.runner, restored), subvolume_info(ctx.runner, received)
        if not (info and src) or info.get("Parent UUID") != src.get("UUID") or "readonly" in info.get("Flags", ""):
            return False
        for path in back:
            a, b = ctx.host.path(os.path.join(live, path)), ctx.host.path(os.path.join(restored, path))
            if os.path.lexists(a) != os.path.lexists(b):
                found[:] = ["%s is %s on this system and %s in the copy" % (
                    path, *("there" if os.path.lexists(x) else "missing" for x in (a, b)))]
                return False
            differs = []
            if os.path.isdir(a) and not os.path.islink(a):
                with activity("comparing %s with this system's" % path, "entries") as act:
                    differs = compare_trees(a, b, limit=5, seen=act.add)
            if differs:
                found[:] = ["%s differs from this system's: %s" % (path, "; ".join(differs))]
                return False
        return not any(plan.ids.target("uid", u) != u or plan.ids.target("gid", g) != g
                       for u, g, rel in owners(ctx, restored) if not _under(rel, back))

    return Step(COPY_STEP, lines, apply, verify, lambda: "; ".join(found))


def _under(rel: str, paths: Set[str] | List[str]) -> bool:
    return any(rel == p or rel.startswith(p + "/") for p in paths)


def _remap(ctx: Context, ids: IdMap, path: str, skip: Set[str]) -> int:
    """chown the entries below `path` whose owner has another number here, except those under `skip` (this
    system's own); the number of entries changed."""
    batches: Dict[str, List[str]] = {}
    for uid, gid, rel in owners(ctx, path):
        if _under(rel, skip):
            continue
        new = (ids.target("uid", uid), ids.target("gid", gid))
        if new != (uid, gid):
            batches.setdefault("%d:%d" % new, []).append(os.path.join(path, rel) if rel else path)
    for owner, paths in sorted(batches.items()):
        for i in range(0, len(paths), CHOWN_BATCH):
            ctx.runner.run(["chown", "-h", owner, "--"] + paths[i:i + CHOWN_BATCH], mutating=True)
    return sum(len(p) for p in batches.values())


def steps(ctx: Context, progress: Progress, plan: VarPlan) -> List[Step]:
    return [receive_step(ctx, progress, plan), copy_step(ctx, plan), exchange_step(ctx, progress, STEP, "var")]


def var_restored(progress: Progress) -> bool:
    """Whether B7 put the backup's var in place (phase C relabels it)."""
    return progress.done(STEP) and COPY_STEP in progress.state.get("steps", {})


def flatpak_from_backup(progress: Progress) -> bool:
    """Whether B7 brought the backup's `lib/flatpak` (then C2 installs nothing from the list)."""
    return var_restored(progress) and bool(progress.data(COPY_STEP).get("flatpak_from_backup"))
