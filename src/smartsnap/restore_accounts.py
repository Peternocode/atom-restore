"""B6, the accounts (spec 7.6, ADR-0042, ADR-0063): the users and groups of the backup merged into those of the fresh
system by name, not copied, so that the image's own accounts keep the numbers this system gave them.

- A user or group of the backup that this system lacks (neither in /etc nor in /usr/lib) is added with its old
  number; a number taken here by another name stops the run.
- A group of the backup's /etc/group that this system has only in /usr/lib/group (an image group the person was
  added to) is added to /etc/group with this system's number.
- The members of a group are those of both systems that exist after the merge.
- The backup's line of /etc/shadow is taken for every user of the backup but root, the password hash with it
  (ADR-0063); root keeps this system's.
- The ranges of /etc/subuid and /etc/subgid of a user of the backup are the backup's; a range that overlaps one of
  another user here stops the run.

The pure part (`merge`) takes the texts and gives the new texts; the step writes them, each old file kept beside
itself as `<name>.before-restore.<time>` (D7).
"""
from __future__ import annotations

import os
from typing import Any, Dict, List, Set

from .context import Context
from .differences import ACCOUNT_FILES
from .errors import PreconditionError
from .files import atomic_write
from .parsers import parse_account_file
from .progress import Progress, Step
from .text import aside_stamp

FILES = ACCOUNT_FILES  # the files the rule `accounts` of the list holds (E.23)
FIRST_PERSON = 1000  # UID_MIN of login.defs: the users a person made
LOCKED = ("", "!", "!!", "*", "!*")  # a field of shadow with no password
IMAGE = {"passwd": "/usr/lib/passwd", "group": "/usr/lib/group"}  # the image's own accounts (3.2)
STEP = "B6.accounts"
Records = List[List[str]]


class Merge:
    """The result of `merge`: the new text of each file that changes, what is shown, what stops the run."""

    def __init__(self) -> None:
        self.texts: Dict[str, str] = {}
        self.users: List[str] = []          # added
        self.groups: List[str] = []         # added
        self.members: List[str] = []        # "user in group", added memberships
        self.passwords: List[str] = []      # users whose line of shadow is the backup's
        self.ranges: List[str] = []         # users whose subuid/subgid are the backup's
        self.problems: List[str] = []

    def lines(self) -> List[str]:
        out = []
        for title, items in (("add users", self.users), ("add groups", self.groups), ("add to groups", self.members),
                             ("subordinate ids of the backup for", self.ranges)):
            if items:
                out.append("%s: %s" % (title, ", ".join(items)))
        if self.passwords:
            out.append("passwords of the backup for: %s (the password typed at the installation stops working)"
                       % ", ".join(self.passwords))
        return out + ["stops: " + p for p in self.problems]


def _text(records: Records) -> str:
    return "".join(":".join(r) + "\n" for r in records)


def _members(field: str) -> List[str]:
    return [m for m in field.split(",") if m]


def merge(old: Dict[str, str], here: Dict[str, str], image: Dict[str, str]) -> Merge:
    """`old`, `here`: the texts of FILES of the backup and of this system's /etc; `image`: /usr/lib/passwd and
    /usr/lib/group of this system."""
    m = Merge()
    rec = {k: parse_account_file(here.get(k, ""), k) for k in FILES}
    was = {k: parse_account_file(old.get(k, ""), k) for k in FILES}
    img = {k: parse_account_file(image.get(k, ""), k) for k in IMAGE}

    group_number = _merge_groups(m, rec, was, img)
    users = _merge_users(m, rec, was, img, group_number)
    _merge_members(m, rec["group"], was["group"], users, field=3)
    _merge_shadow(m, rec, was, users)
    for kind in ("subuid", "subgid"):
        _merge_ranges(m, rec, was, users, kind)
    for kind in FILES:
        new = _text(rec[kind])
        if new != _text(parse_account_file(here.get(kind, ""), kind)):
            m.texts[kind] = new
    m.members = sorted(set(m.members))
    return m


def _merge_groups(m: Merge, rec: Dict[str, Records], was: Dict[str, Records], img: Dict[str, Records]) -> Dict[str, int]:
    """Groups missing here added; the number of every group by name after the merge."""
    number = {g[0]: int(g[2]) for g in img["group"] + rec["group"]}
    taken = {int(g[2]): g[0] for g in img["group"] + rec["group"]}
    etc = {g[0] for g in rec["group"]}
    for g in was["group"]:
        name, gid = g[0], int(g[2])
        if name in etc:
            continue
        if name in number:  # an image group the person was added to: its line moves to /etc with this number
            rec["group"].append([name, g[1], str(number[name]), ""])
            if not any(s[0] == name for s in rec["gshadow"]):
                rec["gshadow"].append([name, "!", "", ""])
            continue
        if gid in taken:
            m.problems.append("group %s (%d): the number is taken here by %s" % (name, gid, taken[gid]))
            continue
        rec["group"].append([name, g[1], str(gid), ""])
        old_gshadow = next((s for s in was["gshadow"] if s[0] == name), [name, "!", "", ""])
        rec["gshadow"].append(old_gshadow[:3] + [""])
        number[name], taken[gid] = gid, name
        m.groups.append(name)
    return number


def _merge_users(m: Merge, rec: Dict[str, Records], was: Dict[str, Records], img: Dict[str, Records],
                 group_number: Dict[str, int]) -> Set[str]:
    """Users missing here added with their old number and the number of their old primary group here; the names
    of every user after the merge."""
    names = {u[0] for u in img["passwd"] + rec["passwd"]}
    taken = {int(u[2]): u[0] for u in img["passwd"] + rec["passwd"]}
    old_group = {int(g[2]): g[0] for g in was["group"]}
    for u in was["passwd"]:
        name, uid, gid = u[0], int(u[2]), int(u[3])
        if name in names:
            continue
        if uid in taken:
            m.problems.append("user %s (%d): the number is taken here by %s" % (name, uid, taken[uid]))
            continue
        primary = group_number.get(old_group.get(gid, ""), gid)
        rec["passwd"].append(u[:3] + [str(primary)] + u[4:])
        names.add(name)
        taken[uid] = name
        m.users.append(name)
    return names


def _merge_members(m: Merge, here: Records, old: Records, users: Set[str], field: int) -> None:
    """The members of each group of /etc that the backup's line of the same group adds, if they exist."""
    old_members = {g[0]: _members(g[field]) for g in old}
    for g in here:
        current = _members(g[field])
        added = [u for u in old_members.get(g[0], []) if u in users and u not in current]
        if added:
            g[field] = ",".join(current + added)
            if field == 3:
                m.members += ["%s in %s" % (u, g[0]) for u in added]


def _merge_shadow(m: Merge, rec: Dict[str, Records], was: Dict[str, Records], users: Set[str]) -> None:
    """The backup's line of shadow for every user of the backup but root; a person's password is named in the plan
    (a user from 1000 on with a hash, ADR-0063). The members of gshadow as those of group."""
    old = {s[0]: s for s in was["shadow"]}
    uid = {u[0]: int(u[2]) for u in was["passwd"]}
    index = {s[0]: i for i, s in enumerate(rec["shadow"])}
    for name in (u[0] for u in was["passwd"]):
        if name == "root" or name not in users or name not in old or (name in index and rec["shadow"][index[name]] == old[name]):
            continue
        if name in index:
            rec["shadow"][index[name]] = list(old[name])
            if uid[name] >= FIRST_PERSON and old[name][1] not in LOCKED:
                m.passwords.append(name)
        else:
            rec["shadow"].append(list(old[name]))
    _merge_members(m, rec["gshadow"], was["gshadow"], users, field=3)


def _merge_ranges(m: Merge, rec: Dict[str, Records], was: Dict[str, Records], users: Set[str], kind: str) -> None:
    old = [r for r in was[kind] if r[0] in users]
    mine = {r[0] for r in old}
    if not mine:
        return
    others = [r for r in rec[kind] if r[0] not in mine]
    for r in old:
        lo, hi = int(r[1]), int(r[1]) + int(r[2])
        for o in others:
            if lo < int(o[1]) + int(o[2]) and int(o[1]) < hi:
                m.problems.append("%s of %s (%s:%s) overlaps that of %s here" % (kind, r[0], r[1], r[2], o[0]))
    new = others + [list(r) for r in old]
    if sorted(map(tuple, new)) != sorted(map(tuple, rec[kind])):
        rec[kind] = new
        for r in old:
            if r[0] not in m.ranges:
                m.ranges.append(r[0])


# --- the step ---------------------------------------------------------------------------------------------

def plan(ctx: Context, old: Dict[str, str]) -> Merge:
    here = {k: ctx.host.read_text("/etc/" + k) or "" for k in FILES}
    image = {k: ctx.host.read_text(p) or "" for k, p in IMAGE.items()}
    return merge(old, here, image)


def step(ctx: Context, progress: Progress, old: Dict[str, str]) -> Step:
    """The accounts, before the files of /etc in B6 (`restorecon -R /etc` of B6 labels what it writes)."""

    def lines() -> List[str]:
        merged = plan(ctx, old)
        return ["merge the accounts of the backup by name (7.6)"] + merged.lines() if merged.texts else []

    def apply() -> Dict[str, Any]:
        merged = plan(ctx, old)
        if merged.problems:
            raise PreconditionError("the accounts cannot be merged: %s" % "; ".join(merged.problems))
        stamp = progress.state.get("etc_stamp")
        if not stamp:
            stamp = progress.state["etc_stamp"] = aside_stamp(ctx.now())
            progress.save()
        aside = []
        for kind, text in sorted(merged.texts.items()):
            live = ctx.host.path("/etc/" + kind)
            kept = "%s.before-restore.%s" % (live, stamp)
            if os.path.lexists(live) and not os.path.lexists(kept) and not ctx.runner.dry_run:
                with open(live, "rb") as fh:
                    atomic_write(kept, fh.read(), os.stat(live).st_mode & 0o7777)
                aside.append("/etc/%s.before-restore.%s" % (kind, stamp))
            if not ctx.runner.dry_run:
                atomic_write(live, text.encode())
        return {"users": merged.users, "groups": merged.groups, "members": merged.members,
                "passwords": merged.passwords, "ranges": merged.ranges, "kept_aside": aside}

    def verify() -> bool:
        return not plan(ctx, old).texts  # merged: a second merge changes nothing

    return Step(STEP, lines, apply, verify)


def old_texts(files: Dict[str, Any]) -> Dict[str, str]:
    """The account files of the backup from the entries of etc.tar (`restore_etc.read_tar`)."""
    return {k: files[k].data.decode("utf-8", "replace") for k in FILES if k in files}
