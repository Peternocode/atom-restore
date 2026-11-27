"""B7: the directories taken from the backup's `var` (spec 7.5, E.21).

Every offered directory is taken where possible, and the person changes that with the template of section 8. The
current `var` is snapshotted to `<pool>/var.restored`, each taken directory is copied into it from the backup's
`var` snapshot with `cp -a --reflink=auto`, files owned by a system id that has another number here get the id of
the same name, and then `var.restored` and `var` are exchanged like `home` in B5.
"""
from __future__ import annotations

import dataclasses
import os
from typing import Any, Dict, List, Optional, Set, Tuple

from .bundle import Bundle
from .capture import DMI_FIELDS, machine_identity
from .context import Context, fs_usage, subvolume_info
from .differences import VAR_NEVER
from .errors import PreconditionError
from .fstree import compare_trees
from .parsers import parse_group, parse_passwd
from .progress import Progress, Step, exchange_step
from .ui import human_size

TAKE, KEEP = "take", "keep"
ALWAYS, SAME_MACHINE = "always", "same machine"
OFFERED = (("lib/flatpak", ALWAYS), ("lib/containers", ALWAYS), ("lib/bluetooth", SAME_MACHINE),
           ("lib/fprint", SAME_MACHINE), ("lib/boltd", SAME_MACHINE), ("usrlocal", ALWAYS))
NOTES = {"lib/flatpak": "step C2 then installs nothing from the list",
         "usrlocal": "brings back the old /usr/local/bin/smartsnap and its units, not enabled; step C4 replaces them"}
NEVER = VAR_NEVER  # never taken (7.5): the rules of `var` of the list of differences (E.23)
COPY_STEP, STEP = "B7.copy", "B7"
SWITCHES = "var_switches"  # in the state: the answers of the template, present once they were confirmed
CHOWN_BATCH = 200


@dataclasses.dataclass
class Directory:
    path: str                   # relative to /var
    action: str                 # take or keep
    default: str
    size: int                   # bytes, `du -sb` of the backup's copy
    owners: Dict[Tuple[str, int], int]  # ("uid" or "gid", number): entries, for the numbers the backup names
    offered: bool = True        # False: added with --var-take


@dataclasses.dataclass
class VarPlan:
    directories: List[Directory]
    unavailable: List[Tuple[str, str]]   # offered, but not possible here: (path, why)
    free: Optional[int]                  # bytes free on the pool
    ids: "IdMap"
    only_in_backup: List[str] = dataclasses.field(default_factory=list)  # not offered, and absent here (7.5)

    def taken(self) -> List[Directory]:
        return [d for d in self.directories if d.action == TAKE]

    def needed(self) -> int:
        return sum(d.size for d in self.taken())

    def problems(self) -> List[str]:
        """What stops the run for the directories taken now: too little room, ids with no counterpart here."""
        out = []
        if self.free is not None and self.needed() > self.free:
            out.append("the taken directories need %s and the pool has %s free; leave some out with --var-keep DIR "
                       "or at the question" % (human_size(self.needed()), human_size(self.free)))
        lost = sorted({self.ids.lost(k, n) for d in self.taken() for (k, n) in d.owners if self.ids.lost(k, n)})
        if lost:
            out.append("files in the taken directories belong to accounts that do not exist here: %s; create them, "
                       "or leave those directories out" % ", ".join(lost))
        return out


# --- the decision -------------------------------------------------------------------------------------------

def same_machine(recorded: Dict[str, Any], current: Dict[str, Any]) -> bool:
    """7.5: the DMI fields that both systems know are equal (at least one), and every Bluetooth adapter of the
    backup is here."""
    known = [f for f in DMI_FIELDS if recorded.get(f) and current.get(f)]
    adapters = set(recorded.get("bluetooth_adapters") or []) <= set(current.get("bluetooth_adapters") or [])
    return bool(known) and all(recorded[f] == current[f] for f in known) and adapters


def never_reason(path: str) -> Optional[str]:
    """Why a path is refused (7.5 "never taken"): a never-taken path, one under it, or one that holds it."""
    if not path or path.startswith("/") or ".." in path.split("/") or path in (".",):
        return "not a directory below /var"
    for n in NEVER:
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

    old = by_id([bundle.read_text("etc-passwd"), bundle.read_text("usr-lib-passwd")],
                [bundle.read_text("etc-group"), bundle.read_text("usr-lib-group")])
    here = by_id([ctx.host.read_text(p) or "" for p in ("/etc/passwd", "/usr/lib/passwd")],
                 [ctx.host.read_text(p) or "" for p in ("/etc/group", "/usr/lib/group")])
    return IdMap(old, {k: {name: n for n, name in v.items()} for k, v in here.items()})


def owners(ctx: Context, path: str) -> List[Tuple[int, int, str]]:
    """(uid, gid, path relative to `path`) of every entry below and at `path`, with `find`."""
    out = ctx.runner.run(["find", path, "-printf", "%U %G %P\\0"]).stdout
    entries = []
    for rec in out.split("\0"):
        if rec:
            uid, gid, rel = rec.split(" ", 2)
            entries.append((int(uid), int(gid), rel))
    return entries


def _directory(ctx: Context, source: str, path: str, action: str, ids: IdMap, offered: bool) -> Directory:
    full = os.path.join(source, path)
    size = int(ctx.runner.run(["du", "-sb", full]).stdout.split()[0])
    counts: Dict[Tuple[str, int], int] = {}
    for uid, gid, _ in owners(ctx, full):
        for key in (("uid", uid), ("gid", gid)):
            if key[1] in ids.old[key[0]]:
                counts[key] = counts.get(key, 0) + 1
    return Directory(path, action, TAKE if offered else KEEP, size, counts, offered)


def merge_switches(progress: Progress, take: Optional[List[str]], keep: Optional[List[str]]) -> Dict[str, str]:
    """The flags of this run over the answers of earlier runs (`var_switches`); saved only with `save_switches`."""
    switches: Dict[str, str] = dict(progress.state.get(SWITCHES) or {})
    for paths, action in ((take or [], TAKE), (keep or [], KEEP)):
        for p in paths:
            switches[normalize(p)] = action
    return switches


def save_switches(progress: Progress, plan: VarPlan) -> None:
    progress.state[SWITCHES] = {d.path: d.action for d in plan.directories if d.action != d.default}
    progress.save()


def build_plan(ctx: Context, bundle: Bundle, source: str, switches: Dict[str, str]) -> VarPlan:
    """The plan of 7.5 for the backup's `var` at `source`."""
    for path in sorted(switches):
        why = never_reason(path)
        if why:
            raise PreconditionError("--var-take %s: %s" % (path, why))
    ids = id_map(ctx, bundle)
    exists = lambda p: os.path.isdir(ctx.host.path(os.path.join(source, p)))  # noqa: E731
    directories, unavailable = [], []
    for path, when in OFFERED:
        if not exists(path):
            unavailable.append((path, "not in the backup"))
        elif when == SAME_MACHINE and not same_machine(bundle.read_json("machine.json"), machine_identity(ctx, [])):
            unavailable.append((path, "the backup is of another machine"))
        else:
            directories.append(_directory(ctx, source, path, switches.get(path, TAKE), ids, True))
    offered = {p for p, _ in OFFERED}
    for path in sorted(p for p, a in switches.items() if p not in offered and a == TAKE):
        if not exists(path):
            raise PreconditionError("--var-take %s: not a directory in the backup's var (%s)" % (path, source))
        directories.append(_directory(ctx, source, path, TAKE, ids, False))
    unknown = sorted(p for p, a in switches.items() if a == KEEP and p not in {d.path for d in directories})
    if unknown:
        raise PreconditionError("--var-keep names directories the plan offers; these are not in it: %s"
                                % ", ".join(unknown))
    return VarPlan(directories, unavailable, fs_usage(ctx, ctx.cfg.pool).get("free_bytes"), ids,
                   only_in_backup(ctx, source, {d.path for d in directories} | offered))


def only_in_backup(ctx: Context, source: str, known: Set[str]) -> List[str]:
    """The directories of the backup's `var` and `var/lib` that the plan does not offer and that this fresh system
    does not have: something the person added, shown so that they can take it with --var-take (7.5). The fresh
    system is the reference, so no list of what an image creates is needed; whether one is worth taking cannot be
    seen, so none is offered."""
    fresh = lambda p: ctx.host.path(os.path.join(ctx.cfg.pool, "var", p))  # noqa: E731  (the live var, as B7 copies)
    found = []
    for parent in ("", "lib"):
        top = ctx.host.path(os.path.join(source, parent))
        try:
            names = sorted(os.listdir(top))
        except OSError:
            continue
        for name in names:
            path = os.path.join(parent, name) if parent else name
            if (path == "lib" or path in known or never_reason(path) or not os.path.isdir(os.path.join(top, name))
                    or os.path.islink(os.path.join(top, name)) or os.path.lexists(fresh(path))):
                continue
            found.append(path)
    return found


def switch(d: Directory) -> None:
    d.action = KEEP if d.action == TAKE else TAKE


def format_plan(plan: VarPlan) -> List[str]:
    """The lines of B7 and the table of its template (section 8)."""
    lines = ["copy from the backup into var.restored, then exchange it with var; the old var is kept as "
             "var.before-restore.<time> (7.5)"]
    width = len(str(len(plan.directories)))
    name = max([len(d.path) for d in plan.directories] + [0])
    for n, d in enumerate(plan.directories, 1):
        notes = [NOTES[d.path]] if d.path in NOTES and d.action == TAKE else []
        if not d.offered:
            notes.append("added with --var-take")
        elif d.action != d.default:
            notes.append("switched")
        lines.append("%*d %s  %-*s %9s%s" % (width, n, d.action, name, d.path, human_size(d.size),
                                             "  (%s)" % "; ".join(notes) if notes else ""))
        if d.action == TAKE:
            lines += ["%s         %s" % (" " * width, x) for x in plan.ids.shifted(d.owners)]
    for path, why in plan.unavailable:
        lines.append("not offered: %s (%s)" % (path, why))
    if plan.only_in_backup:
        lines.append("only in the backup, not offered: %s (--var-take DIR takes one)" % ", ".join(plan.only_in_backup))
    lines.append("to copy: %s; free on the pool: %s" % (human_size(plan.needed()),
                                                         human_size(plan.free) if plan.free is not None else "unknown"))
    lines += ["stops: " + p for p in plan.problems()]
    if plan.directories:
        lines.append("switch a directory by its number at the question, or with --var-take DIR or --var-keep DIR "
                     "(relative to /var)")
    return lines


# --- the steps ----------------------------------------------------------------------------------------------

def copy_step(ctx: Context, plan: VarPlan, source: str) -> Step:
    """B7, the copy: `var` snapshotted to `var.restored`, each taken directory replaced there by the backup's
    copy, then the shifted ids remapped by name."""
    pool = ctx.cfg.pool
    live, restored = os.path.join(pool, "var"), os.path.join(pool, "var.restored")

    def lines() -> List[str]:
        return format_plan(plan) if plan.taken() else []

    def apply() -> Dict[str, Any]:
        if subvolume_info(ctx.runner, restored) is None:
            ctx.runner.run(["btrfs", "subvolume", "snapshot", live, restored], mutating=True)
        remapped = 0
        for d in plan.taken():
            dst = os.path.join(restored, d.path)
            if os.path.lexists(ctx.host.path(dst)):
                ctx.runner.run(["rm", "-rf", "--one-file-system", dst], mutating=True)
            ctx.runner.run(["mkdir", "-p", os.path.dirname(dst)], mutating=True)
            ctx.runner.run(["cp", "-a", "--reflink=auto", "--no-target-directory", os.path.join(source, d.path), dst],
                           mutating=True)
            remapped += _remap(ctx, plan.ids, dst)
        return {"taken": [d.path for d in plan.taken()], "remapped": remapped}

    def verify() -> bool:
        info, var = subvolume_info(ctx.runner, restored), subvolume_info(ctx.runner, live)
        if not (info and var) or info.get("Parent UUID") != var.get("UUID") or "readonly" in info.get("Flags", ""):
            return False
        for d in plan.taken():
            src, dst = os.path.join(source, d.path), os.path.join(restored, d.path)
            if not os.path.isdir(ctx.host.path(dst)):
                return False
            if compare_trees(ctx.host.path(src), ctx.host.path(dst), ignore=("uid", "gid")):
                return False
            want = {rel: (plan.ids.target("uid", u), plan.ids.target("gid", g)) for u, g, rel in owners(ctx, src)}
            if {rel: (u, g) for u, g, rel in owners(ctx, dst)} != want:
                return False
        return True

    return Step(COPY_STEP, lines, apply, verify)


def _remap(ctx: Context, ids: IdMap, path: str) -> int:
    """chown the entries below `path` whose owner has another number here; the number of entries changed."""
    batches: Dict[str, List[str]] = {}
    for uid, gid, rel in owners(ctx, path):
        new = (ids.target("uid", uid), ids.target("gid", gid))
        if new != (uid, gid):
            batches.setdefault("%d:%d" % new, []).append(os.path.join(path, rel) if rel else path)
    for owner, paths in sorted(batches.items()):
        for i in range(0, len(paths), CHOWN_BATCH):
            ctx.runner.run(["chown", "-h", owner, "--"] + paths[i:i + CHOWN_BATCH], mutating=True)
    return sum(len(p) for p in batches.values())


def steps(ctx: Context, progress: Progress, plan: VarPlan, source: str) -> List[Step]:
    return [copy_step(ctx, plan, source), exchange_step(ctx, progress, STEP, "var")]


def taken_paths(progress: Progress) -> Set[str]:
    """What B7 took, for phase C (C1 relabels it, C2 skips the Flatpaks when `lib/flatpak` is among them)."""
    return set(progress.data(COPY_STEP).get("taken", []))
