"""The whole difference between a backup and the system it is restored onto (spec 7.8, ADR-0057, ADR-0071).

`restore system` computes it before its first question about the restore and again after the restore, and shows it
the same way both times: every line under the rule of the list of differences that explains it (E.23), under what the
restore does with it (taken from the backup, set aside), or as not explained; a line is never dropped. The terminal
gets a summary of each group (`summary`), the progress directory every line (`write`).

What is compared: the image and the kernel arguments as values, the accounts by name, `/etc` by content (sha256),
mode and owner, `var` by type, size, mtime, mode, owner and xattrs (the quick check of rsync), and of `home` only what
this system has and the backup does not (B5 sets it aside). The checks of the content of `var` and `home` are T-diff
(9.2), in the VM.
"""
from __future__ import annotations

import dataclasses
import fnmatch
import os
import stat as statmod
from typing import Any, Callable, Dict, Iterator, List, Optional, Sequence, Set, Tuple

from . import NAME
from .activity import activity
from .bundle import Bundle
from . import bundle as names
from . import store
from .context import Context
from .differences import (ACCOUNT_FILES, BOTH_DIFFS, ETC_RULES, FRESH_ONLY, INSTALL_BOUND_KARGS, KARG_RULES,
                          OLD_UNCHANGED, VAR_RULES, holds)
from .files import atomic_write
from .parsers import image_name, parse_account_file, parse_config_diff
from .restore_etc import EtcFile, fresh_config_diff, live_tree, never_group, read_tar
from .restore_os import booted_deployment, current_kargs, karg_key, kargs_tokens
from .text import columns, human_size

TAKEN = "taken from the backup"
ASIDE = "only on this system: set aside by the exchange"
CHOSEN = "kept by your choice"
DELETION = "deleted on the old system: kept here unless you choose to delete it (7.6)"
NOT_EXPLAINED = "not explained"
EXCLUDED, OTHER_SUBVOLUME = "excluded by you (exclude add)", "a subvolume of another program"  # rows `subvolume`
ONLY_BACKUP, ONLY_HERE, DIFFERS = "only in the backup", "only on this system", "differs"
BEFORE, AFTER = "before", "after"
WHAT_ORDER = ("image", "kargs", "account", "etc", "var", "home")
RULE_NAMES = {f.name: f for f in ETC_RULES + VAR_RULES + KARG_RULES}
GROUP_ROWS = 10        # the budget of rows of a group in the summary (dust: about the height of the terminal)
GROUP_SHARE = 0.03     # a directory below this share of its group is folded (git diff --dirstat: 3% by default)
NOT_EXPLAINED_SHOWN = 50
COMPARED = ACCOUNT_FILES[:3]  # passwd, group, shadow: the accounts compared by name, the password with them


@dataclasses.dataclass
class Line:
    """One difference: `what` (image, kargs, account, etc, var, home), the path, key or name, how it differs, the
    attributes that differ, the group that explains it, the bytes it holds, and the values where they are short."""
    what: str
    path: str
    change: str
    attributes: List[str]
    group: str
    size: int = 0
    detail: str = ""


@dataclasses.dataclass
class Inputs:
    """What the comparison needs besides the two systems: whether the identity of the backup is kept (the rules with
    `unless: same machine`), the person's switches of B6 and B7 (`--etc-keep`, `--var-keep`, the template), the
    snapshots of the backup, and whether it is the comparison before or after the restore."""
    bundle: Bundle
    home: str
    var: str
    same_machine: bool
    when: str = BEFORE
    etc_kept: Set[str] = dataclasses.field(default_factory=set)
    var_kept: Set[str] = dataclasses.field(default_factory=set)
    fresh_diff: Optional[str] = None  # the config-diff of the new system before B6 wrote /etc; None: ask it now
    image_kept: bool = False  # the person declined the version of the backup at A3


def _after(group: str, when: str) -> str:
    """After the restore, what the restore was to take or set aside and still differs is not explained."""
    return NOT_EXPLAINED if when == AFTER and group in (TAKEN, ASIDE) else group


# --- the image and the kernel arguments ---------------------------------------------------------------------

def image_lines(ctx: Context, bundle: Bundle, when: str, kept: bool = False) -> List[Line]:
    old, new = bundle.read_json(names.IMAGE), booted_deployment(ctx)
    out = []
    if image_name(old.get("reference") or "") != image_name(new.get("reference") or ""):
        out.append(Line("image", "name", DIFFERS, ["value"], NOT_EXPLAINED,
                        detail="%s here, %s in the backup" % (new.get("reference"), old.get("reference"))))
    elif old.get("version") != new.get("version"):
        out.append(Line("image", "version", DIFFERS, ["value"], CHOSEN if kept else _after(TAKEN, when),
                        detail="%s here, %s in the backup" % (new.get("version"), old.get("version"))))
    return out


def karg_lines(ctx: Context, bundle: Bundle, when: str) -> List[Line]:
    old, new = kargs_tokens(bundle.read_text(names.KARGS)), kargs_tokens(current_kargs(ctx))
    rule = KARG_RULES[0].name
    out = []
    for token in sorted(set(old) ^ set(new), key=lambda t: (karg_key(t), t)):
        change = ONLY_BACKUP if token in old else ONLY_HERE
        if karg_key(token) in INSTALL_BOUND_KARGS:
            group = rule
        else:  # A5 adds what the backup has; what only this system has is left as it is
            group = _after(TAKEN, when) if change == ONLY_BACKUP else NOT_EXPLAINED
        out.append(Line("kargs", token, change, ["value"], group))
    return out


# --- the accounts, by name ----------------------------------------------------------------------------------

def _by_name(text: str, kind: str) -> Dict[str, List[str]]:
    return {r[0]: r for r in parse_account_file(text, kind)}


def _account(kind: str, name: str) -> str:
    return "%s %s" % ("user" if kind == "passwd" else "group", name)


def _named(kind: str, was: Dict[str, List[str]], now: Dict[str, List[str]], here: Dict[str, List[str]],
           when: str) -> List[Line]:
    """The users or the groups: missing here (taken), only here or numbered otherwise (the rule `accounts`). An
    account of the image that the backup's /etc does not name is not a difference (it is in /usr/lib on both)."""
    accounts, out = RULE_NAMES["accounts"].name, []
    for name in sorted(set(was) | set(now)):
        if name not in now:
            out.append(Line("account", _account(kind, name), ONLY_BACKUP, ["name"], _after(TAKEN, when)))
        elif name not in was and name in here:
            out.append(Line("account", _account(kind, name), ONLY_HERE, ["name"], accounts))
        elif name in was and was[name][2] != now[name][2]:
            out.append(Line("account", _account(kind, name), DIFFERS, ["number"], accounts,
                            detail="%s here, %s in the backup" % (now[name][2], was[name][2])))
    return out


def _members(was: Dict[str, List[str]], now: Dict[str, List[str]], when: str) -> List[Line]:
    accounts, out = RULE_NAMES["accounts"].name, []
    for name in sorted(set(was) & set(now)):
        old, new = ({m for m in r[name][3].split(",") if m} for r in (was, now))
        out += [Line("account", "%s in group %s" % (m, name), ONLY_BACKUP, ["member"], _after(TAKEN, when))
                for m in sorted(old - new)]
        out += [Line("account", "%s in group %s" % (m, name), ONLY_HERE, ["member"], accounts) for m in sorted(new - old)]
    return out


def account_lines(ctx: Context, old_files: Dict[str, EtcFile], when: str) -> List[Line]:
    """By name (7.6, ADR-0063): a user or group of the backup that is missing here, a number, a password or a
    membership that differs. A number that differs, an account only this system has, root's password, a member only
    this system has: the rule `accounts` (the image's accounts keep the numbers of this system)."""
    old = {k: _by_name(old_files[k].data.decode("utf-8", "replace") if k in old_files else "", k) for k in COMPARED}
    here = {k: _by_name(ctx.host.read_text("/etc/" + k) or "", k) for k in COMPARED}
    now = {k: dict(_by_name(ctx.host.read_text("/usr/lib/" + k) or "", k), **here[k]) for k in ("passwd", "group")}
    out = _named("passwd", old["passwd"], now["passwd"], here["passwd"], when)
    out += _named("group", old["group"], now["group"], here["group"], when) + _members(old["group"], now["group"], when)
    for name in sorted(set(old["shadow"]) & set(here["shadow"])):
        if old["shadow"][name][1] != here["shadow"][name][1]:  # root keeps this system's password (ADR-0063)
            group = RULE_NAMES["accounts"].name if name == "root" else _after(TAKEN, when)
            out.append(Line("account", "password of %s" % name, DIFFERS, ["password"], group))
    return out


# --- /etc ---------------------------------------------------------------------------------------------------

def _etc_attributes(old: Optional[EtcFile], new: Optional[EtcFile]) -> List[str]:
    if old is None or new is None:
        return ["type"]
    found = []
    if old.kind != new.kind:
        found.append("type")
    elif old.data != new.data:
        found.append("content")
    if (old.mode & 0o7777) != (new.mode & 0o7777):
        found.append("mode")
    if (old.uid, old.gid) != (new.uid, new.gid):
        found.append("owner")
    return found


def _etc_group(path: str, old: Optional[EtcFile], here: Optional[EtcFile], flag: Optional[str], fresh: bool,
               inputs: Inputs) -> str:
    """The group of one entry of /etc that differs (the table of 7.8)."""
    rule = never_group(path, inputs.same_machine)
    if rule:
        return rule
    if flag == "D":
        return DELETION if here is not None else NOT_EXPLAINED
    if flag in ("M", "A"):
        if old is None:
            return NOT_EXPLAINED  # in the old diff but not in etc.tar
        if path in inputs.etc_kept:
            return CHOSEN
        return _rule_when(BOTH_DIFFS) if fresh and here is not None else _after(TAKEN, inputs.when)
    return _rule_when(FRESH_ONLY) if fresh or (here is not None and old is None) else _rule_when(OLD_UNCHANGED)


def etc_lines(ctx: Context, inputs: Inputs) -> List[Line]:
    """Every entry of /etc that differs between etc.tar and this system, under its rule (E.23, ADR-0065, ADR-0071):
    a rule of the path; the old system changed it (taken), or both did (the new system's is kept); a deletion of the
    old system; the old system did not change it (the new image's default) or only the new system did."""
    with open(ctx.host.path(inputs.bundle.path(names.ETC_TAR)), "rb") as fh:
        old = read_tar(fh)
    old_flags = {e.path: e.flag for e in parse_config_diff(inputs.bundle.read_text(names.ETC_DIFF))}
    fresh_diff = parse_config_diff(inputs.fresh_diff) if inputs.fresh_diff is not None else fresh_config_diff(ctx)
    new_flags = {e.path: e.flag for e in fresh_diff}
    here = live_tree(ctx)
    out: List[Line] = []
    for path in sorted(set(old) | set(here) | {p for p, f in old_flags.items() if f in "MA"}):
        a, b = old.get(path), here.get(path)
        attributes = _etc_attributes(a, b)
        if attributes:
            group = _etc_group(path, a, b, old_flags.get(path), new_flags.get(path, "") in ("M", "A"), inputs)
            change = ONLY_BACKUP if b is None else ONLY_HERE if a is None else DIFFERS
            entry = b or a
            out.append(Line("etc", path, change, attributes, group, len(entry.data) if entry and entry.kind == "file" else 0))
    return out


def _rule_when(when: str) -> str:
    return next(r.name for r in ETC_RULES if r.when == when)


# --- var and home -------------------------------------------------------------------------------------------

def _xattrs(path: str) -> Dict[str, bytes]:
    try:
        return {n: os.getxattr(path, n, follow_symlinks=False) for n in os.listxattr(path, follow_symlinks=False)}
    except OSError:
        return {}


def _entries(root: str, seen: Callable[[int], None] = lambda n: None) -> Dict[str, os.stat_result]:
    """{path relative to root: lstat} of everything below root on its own device (`du -x`, `rsync -x`): a nested
    subvolume or a mount point is listed and not entered. `seen(n)` after each directory, with its entries
    (ADR-0115)."""
    out: Dict[str, os.stat_result] = {}
    try:
        dev = os.lstat(root).st_dev
    except OSError:
        return out
    stack = [""]
    while stack:
        rel = stack.pop()
        try:
            with os.scandir(os.path.join(root, rel) if rel else root) as it:
                found = list(it)
        except OSError:
            continue
        for e in found:
            r = os.path.join(rel, e.name) if rel else e.name
            try:
                st = e.stat(follow_symlinks=False)
            except OSError:
                continue
            out[r] = st
            if statmod.S_ISDIR(st.st_mode) and st.st_dev == dev:
                stack.append(r)
        seen(len(found))
    return out


def _tree_attributes(a_root: str, b_root: str, rel: str, a: os.stat_result, b: os.stat_result) -> List[str]:
    """The quick check of rsync (size and mtime) and the attributes of `rsync -a -HAX`, of one entry on both sides."""
    if statmod.S_IFMT(a.st_mode) != statmod.S_IFMT(b.st_mode):
        return ["type"]
    found = []
    if statmod.S_ISREG(a.st_mode) and (a.st_size != b.st_size or a.st_mtime_ns != b.st_mtime_ns):
        found.append("content")
    elif statmod.S_ISLNK(a.st_mode) and os.readlink(os.path.join(a_root, rel)) != os.readlink(os.path.join(b_root, rel)):
        found.append("content")
    if statmod.S_IMODE(a.st_mode) != statmod.S_IMODE(b.st_mode):
        found.append("mode")
    if (a.st_uid, a.st_gid) != (b.st_uid, b.st_gid):
        found.append("owner")
    if _xattrs(os.path.join(a_root, rel)) != _xattrs(os.path.join(b_root, rel)):
        found.append("xattrs")
    return found


def _var_rule(rel: str, same_machine: bool) -> Optional[str]:
    parts = rel.split("/")
    for rule in VAR_RULES:
        if holds(rule, same_machine) and any(fnmatch.fnmatchcase("/".join(parts[:n]), p)
                                             for p in rule.patterns for n in range(1, len(parts) + 1)):
            return rule.name
    return None


def _under(rel: str, paths: Set[str]) -> bool:
    return any(rel == p or rel.startswith(p + "/") for p in paths)


def _subvolume_line(what: str, row: Dict[str, Any]) -> Line:
    """A nested subvolume: not in the snapshot, recreated empty (B4) or left as this system has it (E.23)."""
    return Line(what, row["paths"][0], DIFFERS, ["subvolume"], EXCLUDED if row.get("by") == "user" else OTHER_SUBVOLUME)


def var_lines(ctx: Context, inputs: Inputs, subvolume_rows: List[Dict[str, Any]],
              seen: Callable[[int], None] = lambda n: None) -> List[Line]:
    """Every entry of `var` that differs between the backup's snapshot and this system's `/var`: under a rule of
    `var` (E.23), kept by `--var-keep`, taken from the backup, or only here and set aside by the exchange of B7."""
    old_root, new_root = ctx.host.path(inputs.var), ctx.host.path("/var")
    old, new = _entries(old_root, seen), _entries(new_root, seen)
    nested = {r["paths"][0] for r in subvolume_rows if r.get("subvolume") == "var"}
    if ctx.cfg and ctx.cfg.pool.startswith("/var/"):  # the mount point of the pool (7.2), not a part of var
        nested.add(os.path.relpath(ctx.cfg.pool, "/var"))
    out = [_subvolume_line("var", r) for r in subvolume_rows if r.get("subvolume") == "var"]
    for rel in sorted(set(old) | set(new)):
        if _under(rel, nested) or rel == "home" or rel.startswith("home/"):
            continue  # a nested subvolume is a row of its own; /var/home is the subvolume home
        a, b = old.get(rel), new.get(rel)
        attributes = ["type"] if a is None or b is None else _tree_attributes(old_root, new_root, rel, a, b)
        if not attributes:
            continue
        change = ONLY_BACKUP if b is None else ONLY_HERE if a is None else DIFFERS
        rule = _var_rule(rel, inputs.same_machine)
        if rule:
            group = rule
        elif _under(rel, inputs.var_kept):
            group = CHOSEN
        else:
            group = _after(ASIDE if change == ONLY_HERE else TAKEN, inputs.when)
        st = b if change == ONLY_HERE else a
        out.append(Line("var", rel, change, attributes, group, st.st_blocks * 512 if statmod.S_ISREG(st.st_mode) else 0))
    return out


def home_lines(ctx: Context, inputs: Inputs, subvolume_rows: List[Dict[str, Any]],
               seen: Callable[[int], None] = lambda n: None) -> List[Line]:
    """Of `home`, what this system has and the backup does not (B5 sets it aside with the old `home`), and the nested
    subvolumes, recreated empty (B4). What the backup brings is the whole snapshot and is not walked (ADR-0071)."""
    backup, here = ctx.host.path(inputs.home), ctx.host.path("/var/home")
    nested = {r["paths"][0] for r in subvolume_rows if r.get("subvolume") == "home"}
    out = [_subvolume_line("home", r) for r in subvolume_rows if r.get("subvolume") == "home"]
    for rel, st in sorted(_entries(here, seen).items()):
        if _under(rel, nested) or rel == f".{NAME}" or rel.startswith(f".{NAME}/"):
            continue  # the capture bundle is written by every send (5.4)
        if not os.path.lexists(os.path.join(backup, rel)):
            parent = os.path.dirname(rel)
            if parent and not os.path.lexists(os.path.join(backup, parent)):
                continue  # its directory is a line already
            size = sum(s.st_blocks * 512 for r, s in _entries(os.path.join(here, rel)).items()) if statmod.S_ISDIR(st.st_mode) else 0
            out.append(Line("home", rel, ONLY_HERE, ["type"], _after(ASIDE, inputs.when),
                            size + st.st_blocks * 512))
    return out


# --- the whole of it ----------------------------------------------------------------------------------------

def compute(ctx: Context, inputs: Inputs) -> List[Line]:
    """Every line of the difference (ADR-0057)."""
    bundle = inputs.bundle
    with open(ctx.host.path(bundle.path(names.ETC_TAR)), "rb") as fh:
        accounts = read_tar(fh, set(COMPARED))
    rows = bundle.read_json(names.DIFFERENCES)["rules"]
    subvolumes = [r for r in rows if r.get("what") == "subvolume"]
    with activity("comparing the backup with this system", "entries") as act:
        return (image_lines(ctx, bundle, inputs.when, inputs.image_kept) + karg_lines(ctx, bundle, inputs.when)
                + account_lines(ctx, accounts, inputs.when) + etc_lines(ctx, inputs)
                + var_lines(ctx, inputs, subvolumes, act.add) + home_lines(ctx, inputs, subvolumes, act.add))


def _group_order(group: str) -> Tuple[int, int]:
    rule_names = list(RULE_NAMES)
    if group in (TAKEN, ASIDE):
        return (0, (TAKEN, ASIDE).index(group))
    if group in rule_names:
        return (1, rule_names.index(group))
    if group in (EXCLUDED, OTHER_SUBVOLUME):
        return (1, len(rule_names) + (EXCLUDED, OTHER_SUBVOLUME).index(group))
    return (2, (CHOSEN, DELETION, NOT_EXPLAINED).index(group) if group in (CHOSEN, DELETION, NOT_EXPLAINED) else 0)


Row = Tuple[str, int, int]  # (directory, paths, bytes)


def _children(entries: Sequence[Tuple[str, int]], prefix: str) -> List[Row]:
    """The rows one level below `prefix` (the top directories when it is empty), and the directory's own entry as
    `<prefix>/.` when it is a line itself."""
    depth = prefix.count("/") + 1 if prefix else 0
    agg: Dict[str, List[int]] = {}
    for path, size in entries:
        parts = path.split("/")
        if (not prefix or path.startswith(prefix + "/")) and len(parts) > depth:
            acc = agg.setdefault("/".join(parts[:depth + 1]), [0, 0])
            acc[0], acc[1] = acc[0] + 1, acc[1] + size
    rows = [(k, n, s) for k, (n, s) in agg.items()]
    own = [s for p, s in entries if prefix and p == prefix]
    return rows + ([(prefix + "/.", len(own), sum(own))] if own else [])


def _opens(parts: List[Row], entries: Sequence[Tuple[str, int]], weigh, least: float) -> bool:
    """A directory is opened where its weight splits (two children of `least` or more) or along a chain of one
    directory; never down to its files alone (dust shows directories, dirstat counts them)."""
    inner = any(any(p.startswith(r[0] + "/") for p, _ in entries) for r in parts)
    return inner and (len(parts) == 1 or sum(1 for r in parts if weigh(r) >= least) >= 2)


def fold(entries: Sequence[Tuple[str, int]], budget: int = GROUP_ROWS, share: float = GROUP_SHARE) -> List[Row]:
    """The directories of a group as (directory, paths, bytes), the way dust and `git diff --dirstat` show a tree
    (ADR-0071): starting from the top directories, the heaviest row is replaced by its children while the rows stay
    within `budget` and `_opens` allows it; a row below `share` is folded into one last row "…". The weight is the
    bytes, or the count when the group holds no bytes. Every path is counted in one row."""
    by_bytes = sum(s for _, s in entries) > 0

    def weigh(row: Row) -> int:
        return row[2] if by_bytes else row[1]

    rows = _children(entries, "")
    least = share * (sum(weigh(r) for r in rows) or 1)
    tried: Set[str] = set()
    while True:
        open_now = None
        for row in sorted((r for r in rows if r[0] not in tried and not r[0].endswith("/.")), key=weigh, reverse=True):
            tried.add(row[0])
            parts = _children(entries, row[0])
            if _opens(parts, entries, weigh, least) and len(rows) - 1 + len(parts) <= budget:
                open_now = (row, parts)
                break
        if open_now is None:
            break
        rows = [r for r in rows if r != open_now[0]] + open_now[1]
    rows.sort(key=weigh, reverse=True)
    shown = [r for r in rows if weigh(r) >= least][:budget]
    rest = [r for r in rows if r not in shown]
    out = [(name[:-2] if name.endswith("/.") else name, n, s) for name, n, s in shown]
    return out + ([("… %d more" % len(rest), sum(r[1] for r in rest), sum(r[2] for r in rest))] if rest else [])


def _count(n: int, what: str) -> str:
    unit = "path" if what in ("etc", "var", "home") else "line"
    return "%d %s%s" % (n, unit, "" if n == 1 else "s")


SummaryRow = Tuple[str, str, str, str]  # what, the group or a directory, the count, the size


def _label(group: str) -> str:
    return group if group in (TAKEN, ASIDE, CHOSEN, DELETION, NOT_EXPLAINED, EXCLUDED) else "not transferred: " + group


def _told(members: List[Line]) -> List[str]:
    """The lines themselves, as free text under their row: a value, or how the line differs."""
    told = ["%s (%s)" % (x.path, x.detail or "%s: %s" % (x.change, ", ".join(x.attributes)))
            for x in members[:NOT_EXPLAINED_SHOWN]]
    more = len(members) - NOT_EXPLAINED_SHOWN
    return told + (["… %d more, in the file" % more] if more > 0 else [])


def _group_rows(what: str, first: bool, group: str, members: List[Line]) -> Tuple[List[SummaryRow], List[str]]:
    """The row of one group, the folded directories under it, and the free text under them."""
    size = sum(x.size for x in members)
    rows = [(what if first else "", _label(group), _count(len(members), what), human_size(size) if size else "")]
    if what in ("image", "kargs", "account") or group == NOT_EXPLAINED:
        return rows, _told(members)
    if len(members) > 1 and group in (TAKEN, ASIDE, CHOSEN):
        rows += [("", "  " + name, _count(n, what), human_size(b) if b else "")
                 for name, n, b in fold([(x.path, x.size) for x in members])]
    return rows, []


def summary(lines: List[Line]) -> List[str]:
    """What the terminal shows (ADR-0071): per kind of thing, a row per group with its count and size, aligned as a
    table; under it, the values of the image, the kernel arguments and the accounts one by one, every line not
    explained up to NOT_EXPLAINED_SHOWN, or the directories of a larger group of `/etc`, `var` and `home` folded
    (`fold`)."""
    rows: List[SummaryRow] = []
    notes: Dict[int, List[str]] = {}  # free text under the row of that index
    seen: Set[str] = set()
    for what, group, _ in iter_groups(lines):
        members = [x for x in lines if x.what == what and x.group == group]
        mine, told = _group_rows(what, what not in seen, group, members)
        seen.add(what)
        rows += mine
        if told:
            notes[len(rows) - 1] = told
    if not rows:
        return ["  none"]
    out: List[str] = []
    indent = len(max((r[0] for r in rows), key=len)) + 4
    for i, text in enumerate(columns(rows, "  ", right=(2, 3))):
        out.append(text)
        out += [" " * indent + "  " + t for t in notes.get(i, [])]
    return out


def write(ctx: Context, directory: str, lines: List[Line], when: str, backup: Dict[str, Any]) -> Tuple[str, str]:
    """Every line into `difference-<when>.txt` and `.json` of `directory` (the progress directory, 7.2): the text
    for people, the JSON for programs (the report of M15). Returns their paths. Beside them `-summary.txt`, what the
    terminal shows (ADR-0155)."""
    base = os.path.join(directory, "difference-%s" % when)
    ordered = sorted(lines, key=lambda x: (WHAT_ORDER.index(x.what), _group_order(x.group), x.path))
    # only the columns of a known width are aligned: padded to the longest path, every line was some 400 characters
    heads = columns([(x.what, x.group, x.change, human_size(x.size) if x.size else "", ".") for x in ordered], right=(3,))
    text = ["  ".join(t for t in (head[:-1].rstrip(), x.path, ",".join(x.attributes), x.detail) if t)
            for head, x in zip(heads, ordered)]
    data = {"when": when, "backup": backup, "lines": [dataclasses.asdict(x) for x in ordered]}
    if not ctx.runner.dry_run:
        os.makedirs(ctx.host.path(directory), mode=0o700, exist_ok=True)
        atomic_write(ctx.host.path(base + ".txt"), ("\n".join(text) + "\n").encode(), 0o600)
        atomic_write(ctx.host.path(base + ".json"), store.dumps(data), 0o600)
        atomic_write(ctx.host.path(base + "-summary.txt"), ("\n".join(summary(ordered)) + "\n").encode(), 0o600)
    return base + ".txt", base + ".json"


def sizes(lines: List[Line]) -> Dict[str, int]:
    """The bytes of the difference in the two groups the person cares about before the first write (step 7 of 10.4): what
    the restore takes from the backup (`taken`) and what of this system it sets aside (`aside`)."""
    return {"taken": sum(x.size for x in lines if x.group == TAKEN), "aside": sum(x.size for x in lines if x.group == ASIDE)}


def iter_groups(lines: List[Line]) -> Iterator[Tuple[str, str, int]]:
    """(what, group, count) of the lines, in the order of the summary; for a report."""
    for what in WHAT_ORDER:
        mine = [x for x in lines if x.what == what]
        for group in sorted({x.group for x in mine}, key=_group_order):
            yield what, group, sum(1 for x in mine if x.group == group)
