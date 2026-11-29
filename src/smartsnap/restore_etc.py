"""Step B6 of `restore system`: transferring `/etc` (spec 7.6, E.21).

Every entry that the old system's `config-diff` marks `A` or `M` is taken from `etc.tar` (the bundle), except what
a rule of the list of differences holds (E.23, ADR-0062); an entry equal on the fresh system is skipped, and the
person can keep this system's version of any file. The first part decides and touches nothing; the second takes the
fresh reference once, shows the plan and applies it as step B6.
"""
from __future__ import annotations

import configparser
import dataclasses
import difflib
import hashlib
import io
import json
import os
import tarfile
import zlib
from typing import IO, Any, Dict, Iterable, List, NamedTuple, Optional, Set, Tuple

from .bundle import Bundle
from . import bundle as names
from .capture import ETC_TAR_ATTRIBUTES, ETC_TAR_STABLE, image_default_sums
from .context import Context, selinux_enabled
from .differences import SAME_MACHINE, etc_rule, holds
from .errors import Failure, PreconditionError
from .files import atomic_write
from .parsers import ConfigDiffEntry, parse_config_diff
from .progress import Progress, Step
from .restore_accounts import FILES as ACCOUNT_FILES

TAKE, KEEP, SKIP = "take", "keep", "skip"
# The reason of the rule `written by both systems` of E.23 (ADR-0065), as the plan shows it
BOTH_WRITTEN = "written by both systems; this system's is kept"
DEFAULT_SUMS = names.USR_ETC_SUMS  # in the bundle: the image's default of each modified entry (capture, E.2)

SECRET_WORDS = ("psk", "password", "secret", "token", "key", "pass")
HIDDEN = "<hidden>"
UNSET = "(not set)"


class EtcFile(NamedTuple):
    """One entry of an /etc tar: `kind` is file, dir or symlink; `data` the content of a file, the target of a
    symlink, empty for a directory."""
    kind: str
    mode: int
    uid: int
    gid: int
    data: bytes

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.data).hexdigest()


@dataclasses.dataclass
class Item:
    """The plan for one file or symlink of the old diff."""
    path: str
    action: str                 # take, keep or skip
    default: str                # take, or skip when both are equal: before the person's switches
    reason: str
    differences: List[str] = dataclasses.field(default_factory=list)
    overrides_default: bool = False   # a modified file over a default of a newer image (7.6, "Newer image")
    directory: Optional[str] = None   # the directory entry of the diff it is listed under
    deleted: bool = False             # a `D` entry this system has: take means delete it here (kept beside, D7)


@dataclasses.dataclass
class EtcPlan:
    items: List[Item]
    never: Dict[str, int]       # group: number of entries
    deleted: List[str]          # `D` entries this system does not have either: nothing to do
    directories: List[str]      # directory entries of the old diff (created when missing, never extracted alone)
    missing: List[str]          # entries of the old diff that etc.tar does not hold

    def taken(self) -> List[Item]:
        return [i for i in self.items if i.action == TAKE]

    def written(self) -> List[Item]:
        """The taken items that come out of etc.tar, not the deletions."""
        return [i for i in self.taken() if not i.deleted]


def never_group(path: str, same_machine: bool = False) -> Optional[str]:
    """The rule of /etc of the list of differences (E.23) by which `path` is not transferred, when it holds:
    a rule with `unless: same machine` does not hold when the identity of the backup is kept (ADR-0061)."""
    rule = etc_rule(path)
    return rule.name if rule and holds(rule, same_machine) else None


def read_tar(fileobj: IO[bytes], paths: Optional[Set[str]] = None) -> Dict[str, EtcFile]:
    """The entries of a tar of /etc (members named `etc/<path>`), by path relative to /etc; only `paths` when
    given. Hard links and other kinds are left out."""
    out: Dict[str, EtcFile] = {}
    try:
        with tarfile.open(fileobj=fileobj, mode="r|*") as tar:
            for m in tar:
                name = m.name[4:] if m.name.startswith("etc/") else None
                if not name or (paths is not None and name not in paths):
                    continue
                if m.isreg():
                    fh = tar.extractfile(m)
                    out[name] = EtcFile("file", m.mode, m.uid, m.gid, fh.read() if fh else b"")
                elif m.isdir():
                    out[name] = EtcFile("dir", m.mode, m.uid, m.gid, b"")
                elif m.issym():
                    out[name] = EtcFile("symlink", m.mode, m.uid, m.gid, m.linkname.encode())
    except (tarfile.TarError, EOFError, zlib.error) as exc:  # a damaged archive (found by the fuzzer, M10)
        raise Failure("an archive of /etc cannot be read (%s)" % exc)
    return out


def _secret(key: str) -> bool:
    k = key.lower()
    return any(w in k for w in SECRET_WORDS)


def _ini(data: bytes) -> Optional[Dict[Tuple[str, str], str]]:
    """The keys of an INI-style file as {(section, key): value}, or None when it is not one."""
    parser = configparser.ConfigParser(interpolation=None, strict=False, delimiters=("=",), comment_prefixes=("#", ";"),
                                       empty_lines_in_values=False)
    parser.optionxform = str  # type: ignore[assignment,method-assign]
    try:
        parser.read_string(data.decode("utf-8", "replace"))
    except configparser.Error:
        return None
    if not parser.sections():
        return None
    return {(s, k): v for s in parser.sections() for k, v in parser.items(s, raw=True)}


def _shown(key: str, value: Optional[str]) -> str:
    if value is None:
        return UNSET
    return HIDDEN if _secret(key) else value


def _key_differences(path: str, a: Dict[Tuple[str, str], str], b: Dict[Tuple[str, str], str]) -> List[str]:
    """`section.key: old → new` for every key that differs, secrets hidden."""
    out = []
    for sk in sorted(set(a) | set(b)):
        if a.get(sk) == b.get(sk):
            continue
        out.append("%s.%s: %s → %s" % (sk[0], sk[1], _shown(sk[1], a.get(sk)), _shown(sk[1], b.get(sk))))
    return out


def differences(path: str, old: EtcFile, new: EtcFile) -> List[str]:
    """What differs between the old and the fresh file, as the plan shows it (7.6): `section.key: old → new` for
    INI-style files, with secrets hidden, else the number of differing lines; a mode or owner change too."""
    out: List[str] = []
    if old.kind != new.kind:
        out.append("%s → %s" % (old.kind, new.kind))
    elif old.kind == "symlink":
        if old.data != new.data:
            out.append("link: %s → %s" % (old.data.decode(), new.data.decode()))
    elif old.kind == "file" and old.data != new.data:
        a, b = _ini(old.data), _ini(new.data)
        if a is not None and b is not None:
            out += _key_differences(path, a, b)
        else:
            diff = difflib.ndiff(old.data.decode("utf-8", "replace").splitlines(),
                                 new.data.decode("utf-8", "replace").splitlines())
            n = sum(1 for line in diff if line[:1] in "+-")
            out.append("%d differing line%s" % (n, "" if n == 1 else "s"))
    if (old.mode & 0o7777) != (new.mode & 0o7777):
        out.append("mode: %o → %o" % (old.mode & 0o7777, new.mode & 0o7777))
    if (old.uid, old.gid) != (new.uid, new.gid):
        out.append("owner: %d:%d → %d:%d" % (old.uid, old.gid, new.uid, new.gid))
    return out


def equal(old: EtcFile, new: EtcFile) -> bool:
    """Equal in content, mode and owner (7.6)."""
    return (old.kind, old.data, old.mode & 0o7777, old.uid, old.gid) == (new.kind, new.data, new.mode & 0o7777,
                                                                          new.uid, new.gid)


def _directory_of(path: str, directories: Iterable[str]) -> Optional[str]:
    best = None
    for d in directories:
        if path.startswith(d + "/") and (best is None or len(d) < len(best)):
            best = d
    return best


def decide(old_diff: List[ConfigDiffEntry], old_files: Dict[str, EtcFile], fresh_files: Dict[str, EtcFile],
           switches: Optional[Dict[str, str]] = None, newer_image: bool = False,
           image_defaults: Optional[Set[str]] = None, same_machine: bool = False,
           fresh_diff: Optional[List[ConfigDiffEntry]] = None) -> EtcPlan:
    """The plan of 7.6. `old_files` are the entries of etc.tar, `fresh_files` those of the fresh reference (the
    files of the fresh /etc whose path is in the old diff); `switches` are the person's {path: take|keep};
    `image_defaults` the paths whose default the plan flags; `same_machine` the answer of the identity of the
    computer; `fresh_diff` the fresh system's config-diff, for the rule `written by both systems` (ADR-0065)."""
    switches = switches or {}
    in_fresh = {e.path for e in fresh_diff or [] if e.flag in "MA"}
    image_defaults = image_defaults or set()
    never: Dict[str, int] = {}
    deleted, missing, directories, candidates = [], [], [], []
    for e in old_diff:
        group = never_group(e.path, same_machine)
        if e.flag == "D":
            if group or e.path not in fresh_files:
                deleted.append(e.path)
            else:  # deleted on the old system, here it is: kept by default (ADR-0062, E.20)
                candidates.append(e)
            continue
        if group:
            never[group] = never.get(group, 0) + 1
        elif e.path not in old_files:
            missing.append(e.path)
        elif old_files[e.path].kind == "dir":
            directories.append(e.path)
        else:
            candidates.append(e)
    items = []
    for e in candidates:
        if e.flag == "D":
            items.append(Item(e.path, switches.get(e.path, KEEP), KEEP, "deleted on the old system; this system has it",
                              deleted=True))
            continue
        old, new = old_files[e.path], fresh_files.get(e.path)
        rule = etc_rule(e.path)
        if new is None:
            default, reason, diffs = TAKE, "the old system changed it", []
        elif equal(old, new):
            default, reason, diffs = SKIP, "the same on both systems", []
        elif rule is not None and rule.unless == SAME_MACHINE:  # the identity of the backup kept, ADR-0061
            default, reason, diffs = TAKE, "the identity of the backup is kept", differences(e.path, old, new)
        elif e.path in in_fresh:
            default, reason, diffs = KEEP, BOTH_WRITTEN, differences(e.path, old, new)
        else:
            default, reason, diffs = TAKE, "the old system changed the image's default", differences(e.path, old, new)
        items.append(Item(e.path, switches.get(e.path, default), default, reason, diffs,
                          overrides_default=newer_image and e.flag == "M" and e.path in image_defaults,
                          directory=_directory_of(e.path, directories)))
    return EtcPlan(items, never, deleted, directories, missing)


# --- the fresh reference, the plan and step B6 --------------------------------------------------------------

FRESH_DIR = "fresh-etc"  # in <pool>/.smartsnap-restore/ (7.6): kept after the restore, never deleted by the tool
FRESH_DIFF = "config-diff.txt"  # in FRESH_DIR: the `config-diff` of the fresh system, read again by the summary
STEP = "B6"


def _sum(f: EtcFile) -> Dict[str, Any]:
    return {"kind": f.kind, "sha256": f.sha256, "mode": f.mode & 0o7777, "uid": f.uid, "gid": f.gid}


def fresh_config_diff(ctx: Context) -> List[ConfigDiffEntry]:
    """The `config-diff` of the running system, not kept (the whole difference, ADR-0071); B6 keeps its own in the
    reference, taken after the reboot of phase A."""
    return parse_config_diff(ctx.runner.run(["ostree", "admin", "config-diff"]).stdout)


def live_tree(ctx: Context) -> Dict[str, EtcFile]:
    """Every entry of the running /etc by path relative to it, as `live_file` reads it; what cannot be read is left
    out."""
    root = ctx.host.path("/etc")
    out: Dict[str, EtcFile] = {}
    for top, dirs, files in os.walk(root):
        for name in dirs + files:
            rel = os.path.relpath(os.path.join(top, name), root)
            try:
                found = live_file(ctx, rel)
            except OSError:
                continue
            if found is not None:
                out[rel] = found
    return out


class Reference:
    """The fresh system's `config-diff` and its files of the old diff, taken once, before the first write to /etc
    and after the reboot of phase A (7.6): `<pool>/.smartsnap-restore/fresh-etc/` with `config-diff.txt`,
    `files.tar` (tar with the flags of etc.tar) and `sums.json`. A dry run takes it in memory only."""

    def __init__(self, ctx: Context, progress: Progress) -> None:
        self.ctx = ctx
        self.directory = os.path.join(progress.directory, FRESH_DIR)

    def _path(self, name: str) -> str:
        return self.ctx.host.path(os.path.join(self.directory, name))

    def load_or_take(self, old_paths: List[str]) -> Tuple[List[ConfigDiffEntry], Dict[str, EtcFile]]:
        if os.path.exists(self._path("sums.json")):
            with open(self._path(FRESH_DIFF), encoding="utf-8") as fh:
                diff = parse_config_diff(fh.read())
            with open(self._path("files.tar"), "rb") as fh:
                return diff, read_tar(fh)
        return self._take(old_paths)

    def _take(self, old_paths: List[str]) -> Tuple[List[ConfigDiffEntry], Dict[str, EtcFile]]:
        r, host = self.ctx.runner, self.ctx.host
        diff_text = r.run(["ostree", "admin", "config-diff"]).stdout
        diff = parse_config_diff(diff_text)
        present = [p for p in old_paths if os.path.lexists(host.path("/etc/" + p))]
        if present:  # -C is positional in GNU tar: it must come before the list it applies to
            tar_data = r.run(["tar", *ETC_TAR_ATTRIBUTES, *ETC_TAR_STABLE, "-C", host.root, "--no-recursion", "--null",
                              "-T", "-", "-c", "-f", "-"],
                             input=b"".join(b"etc/" + p.encode() + b"\0" for p in present), text=False).stdout
        else:  # nothing of the old diff exists here; tar refuses an empty archive
            buf = io.BytesIO()
            tarfile.open(fileobj=buf, mode="w").close()
            tar_data = buf.getvalue()
        files = read_tar(io.BytesIO(tar_data))
        if not r.dry_run:
            os.makedirs(self._path(""), mode=0o700, exist_ok=True)
            atomic_write(self._path(FRESH_DIFF), diff_text.encode(), 0o600)
            atomic_write(self._path("files.tar"), tar_data, 0o600)
            sums = {p: _sum(f) for p, f in sorted(files.items())}
            atomic_write(self._path("sums.json"), (json.dumps(sums, indent=1, sort_keys=True) + "\n").encode(), 0o600)
        return diff, files


SWITCHES = "etc_switches"  # in the state: the answers of the template, present once they were confirmed


def merge_switches(progress: Progress, take: Optional[List[str]], keep: Optional[List[str]]) -> Dict[str, str]:
    """The flags of this run over the answers of earlier runs (`etc_switches`); saved only with `save_switches`."""
    switches: Dict[str, str] = dict(progress.state.get(SWITCHES) or {})
    for paths, action in ((take or [], TAKE), (keep or [], KEEP)):
        for p in paths:
            switches[p.strip("/").removeprefix("etc/")] = action
    return switches


def save_switches(progress: Progress, plan: EtcPlan) -> None:
    """The answers once the plan is confirmed: every item whose action is not its default."""
    progress.state[SWITCHES] = {i.path: i.action for i in plan.items if i.action != i.default}
    progress.save()


def choices(plan: EtcPlan) -> List[Item]:
    """The items numbered in the template: those that differ from this system, taken or kept by default (7.6)."""
    return [i for i in plan.items if i.default in (TAKE, KEEP)]


def switch(item: Item) -> None:
    item.action = KEEP if item.action == TAKE else TAKE


def live_file(ctx: Context, path: str) -> Optional[EtcFile]:
    """The entry of the running /etc at `path` (relative to /etc), or None."""
    full = ctx.host.path("/etc/" + path)
    try:
        st = os.lstat(full)
    except FileNotFoundError:
        return None
    if os.path.islink(full):
        return EtcFile("symlink", st.st_mode, st.st_uid, st.st_gid, os.readlink(full).encode())
    if os.path.isdir(full):
        return EtcFile("dir", st.st_mode, st.st_uid, st.st_gid, b"")
    with open(full, "rb") as fh:
        return EtcFile("file", st.st_mode, st.st_uid, st.st_gid, fh.read())


def build_plan(ctx: Context, progress: Progress, bundle: Bundle, switches: Dict[str, str],
               booted_version: Optional[str], same_machine: bool) -> Tuple[EtcPlan, Dict[str, EtcFile]]:
    """The plan of 7.6 from the bundle and the fresh reference; the old files are returned for the step."""
    old_diff = parse_config_diff(bundle.read_text(names.ETC_DIFF))
    paths = [e.path for e in old_diff if e.flag in "MA"]
    with open(ctx.host.path(bundle.path(names.ETC_TAR)), "rb") as fh:  # with the accounts, which B6 merges
        old_files = read_tar(fh, set(paths) | set(ACCOUNT_FILES))
    fresh_diff, fresh_files = Reference(ctx, progress).load_or_take(paths + [e.path for e in old_diff if e.flag == "D"])
    if bundle.has(DEFAULT_SUMS):  # the defaults the old system's files were changed from: flag where they changed
        recorded = bundle.read_json(DEFAULT_SUMS)
        here = image_default_sums(ctx, [p for p in paths if p in recorded])
        newer, defaults = True, {p for p in recorded if p in paths and here.get(p) != recorded[p]}
    else:  # a bundle before M13: flag every modified file over a default of a newer image
        newer = bundle.read_json(names.IMAGE).get("version") != booted_version
        defaults = {p for p in paths if os.path.lexists(ctx.host.path("/usr/etc/" + p))}
    plan = decide(old_diff, old_files, fresh_files, switches, newer, defaults, same_machine, fresh_diff)
    unknown = sorted(set(switches) - {i.path for i in plan.items})
    if unknown:
        raise PreconditionError("--etc-take and --etc-keep name files of the plan (relative to /etc); these are not "
                                "in it: %s" % ", ".join(unknown))
    return plan, old_files


def format_plan(plan: EtcPlan) -> List[str]:
    """The lines of B6 (7.6) and the table of its template (section 8): the items with a choice numbered in a stable
    order, each with what is done and why; a file switched from "the same" to take; the rest as counts."""
    numbered = choices(plan)
    taken = plan.taken()
    kept = [i for i in plan.items if i.action == KEEP]
    same = [i for i in plan.items if i.action == SKIP]
    never = sum(plan.never.values())
    lines = ["transfer /etc from the backup (7.6): %d taken, %d kept as on this system, %d the same on both, %d not "
             "transferred by the list of differences (%s)" % (len(taken), len(kept), len(same), never,
                                   ", ".join("%s %d" % (g, n) for g, n in sorted(plan.never.items())) or "none")]
    width = len(str(len(numbered)))
    for n, i in enumerate(numbered, 1):
        lines += _item_lines("%*d" % (width, n), i)
    for i in taken:
        if i not in numbered:
            lines += _item_lines(" " * width, i)
    if any(i.deleted for i in plan.items):
        lines.append("a file deleted on the old system may be one the new image needs (deleting nsswitch.conf stops "
                     "the system from starting, E.20): delete only what you know; a deleted file is kept beside it")
    for p in plan.deleted:
        lines.append("deleted on the old system and not here either: %s" % p)
    for p in plan.missing:
        lines.append("in the old diff but not in etc.tar, not acted on: %s" % p)
    if numbered:
        lines.append("switch a file by its number at the question, or with --etc-take PATH or --etc-keep PATH "
                     "(relative to /etc)")
    return lines


def _item_lines(number: str, i: Item) -> List[str]:
    note = " (switched)" if i.action != i.default else ""
    action = "delete" if i.deleted and i.action == TAKE else i.action
    flag = "; overrides the default of the newer image" if i.overrides_default and i.action == TAKE else ""
    lines = ["%s %s  %s: %s%s%s" % (number, action, i.path, i.reason, note, flag)]
    if i.differences:
        lines += ["%s         %s" % (" " * len(number), x) for x in i.differences]
    return lines


def etc_step(ctx: Context, progress: Progress, bundle: Bundle, plan: EtcPlan, old_files: Dict[str, EtcFile]) -> Step:
    """B6: the taken files out of etc.tar with their attributes, an existing file first copied beside itself as
    `<name>.before-restore.<ts>`, the directories of the old diff created only when missing; then `restorecon`.
    What is taken is read from the plan when the step runs: the template may have switched items (section 8)."""

    def lines() -> List[str]:
        return format_plan(plan) if plan.taken() or any(i.action == KEEP for i in plan.items) else []

    def apply() -> Dict[str, Any]:
        stamp = progress.state.get("etc_stamp")
        if not stamp:
            stamp = progress.state["etc_stamp"] = ctx.now().strftime("%Y%m%dT%H%M%S")
            progress.save()
        taken = plan.written()
        aside = []
        for i in plan.taken():
            live, kept = "/etc/" + i.path, "/etc/%s.before-restore.%s" % (i.path, stamp)
            if i.deleted:  # the deletion of the old system: the file moves aside, nothing is removed (D7)
                if os.path.lexists(ctx.host.path(live)):
                    ctx.runner.run(["mv", "-T", live, kept], mutating=True)
                    aside.append(kept)
            elif os.path.lexists(ctx.host.path(live)) and not os.path.lexists(ctx.host.path(kept)):
                ctx.runner.run(["cp", "-a", "--no-target-directory", live, kept], mutating=True)
                aside.append(kept)
        dirs = [d for d in plan.directories if any(i.path.startswith(d + "/") for i in taken)
                and not os.path.lexists(ctx.host.path("/etc/" + d))]
        members = dirs + [i.path for i in taken]
        if members:
            ctx.runner.run(["tar", *ETC_TAR_ATTRIBUTES, "--same-permissions", "-C", ctx.host.root, "--no-recursion",
                            "--null", "-T", "-", "-x", "-f", ctx.host.path(bundle.path(names.ETC_TAR))],
                           input=b"".join(b"etc/" + m.encode() + b"\0" for m in members), text=False, mutating=True)
        if selinux_enabled(ctx):
            ctx.runner.run(["restorecon", "-R", "/etc"], mutating=True)
        return {"taken": [i.path for i in taken], "deleted": [i.path for i in plan.taken() if i.deleted],
                "kept_aside": aside, "directories": dirs}

    def verify() -> bool:
        if any(i.deleted and live_file(ctx, i.path) is not None for i in plan.taken()):
            return False
        for i in plan.written():
            now, want = live_file(ctx, i.path), old_files[i.path]
            if now is None or (now.kind, now.data, now.mode & 0o7777) != (want.kind, want.data, want.mode & 0o7777):
                return False
        if not selinux_enabled(ctx):
            return True
        res = ctx.runner.run(["restorecon", "-n", "-R", "-v", "/etc"], check=False)
        return res.returncode == 0 and not res.stdout.strip()

    return Step(STEP, lines, apply, verify)
