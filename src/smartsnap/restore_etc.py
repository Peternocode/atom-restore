"""Step B6 of `restore system`: transferring `/etc` (spec 7.6, E.21).

The old system's `config-diff` and `etc.tar` (from the bundle) are compared with the fresh system's own diff and
files, and every changed file of the old system gets a default: take it, keep the fresh one, or skip it when both
are equal. A few groups are never transferred. The first part decides and touches nothing; the second takes the
fresh reference once, shows the plan and applies it as step B6.
"""
from __future__ import annotations

import configparser
import dataclasses
import difflib
import fnmatch
import hashlib
import io
import json
import os
import tarfile
import zlib
from typing import IO, Any, Dict, Iterable, List, NamedTuple, Optional, Set, Tuple

from .bundle import Bundle
from .capture import ETC_TAR_ATTRIBUTES, ETC_TAR_STABLE
from .context import Context, selinux_enabled
from .errors import Failure, PreconditionError
from .files import atomic_write
from .parsers import ConfigDiffEntry, parse_config_diff
from .progress import Progress, Step
from .render import UDEV_RULE_PATH

TAKE, KEEP, SKIP = "take", "keep", "skip"

# The groups of 7.6 that are wrong on any new system; matched against the path relative to /etc.
_ACCOUNTS = ("passwd", "group", "shadow", "gshadow", "subuid", "subgid")
NEVER_GROUPS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("accounts", _ACCOUNTS + tuple(a + "-" for a in _ACCOUNTS) + (".pwd.lock",)),
    ("install- or machine-bound", ("fstab", "crypttab", "machine-id", "hostname", "resolv.conf", "mtab", "adjtime",
                                   "nvme/hostid", "nvme/hostnqn", "sysconfig/anaconda", ".updated",
                                   ".rpm-ostree-shadow-mode-fixed*.stamp", ".fedora-kinoite-*",
                                   "smartsnap/keys", "smartsnap/keys/*")),
    ("image bookkeeping", ("bazzite", "bazzite/*")),
    ("policy store", ("selinux/targeted", "selinux/targeted/*")),
    ("runtime state tied to numeric ids", ("systemd/system.control", "systemd/system.control/*")),
    # written by `install` in step C4 with the binary they start and the new key; config.toml is the person's (7.6)
    ("smartsnap's own generated files", ("smartsnap/*.conf", "systemd/system/smartsnap-*", "systemd/system/*/smartsnap-*",
                                         UDEV_RULE_PATH[len("/etc/"):], "xdg/autostart/smartsnap-restore.desktop")),
)
# Files the installer writes from the person's choices: when they differ, the old one is the default (7.6).
KNOWN_USER_SETTINGS = frozenset(("locale.conf", "vconsole.conf", "X11/xorg.conf.d/00-keyboard.conf"))
SECRET_WORDS = ("psk", "password", "secret", "token", "key", "pass")
HIDDEN = "<hidden>"
# Different on every installation and every connection: ignored when comparing NetworkManager profiles (7.6).
NM_IGNORED = frozenset((("connection", "uuid"), ("connection", "timestamp")))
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
    default: str                # what the rules of 7.6 chose, before the person's switches
    reason: str
    differences: List[str] = dataclasses.field(default_factory=list)
    overrides_default: bool = False   # a modified file over a default of a newer image (7.6, "Newer image")
    directory: Optional[str] = None   # the directory entry of the diff it is listed under


@dataclasses.dataclass
class EtcPlan:
    items: List[Item]
    never: Dict[str, int]       # group: number of entries
    deleted: List[str]          # `D` entries: listed, not acted on
    directories: List[str]      # directory entries of the old diff (created when missing, never extracted alone)
    missing: List[str]          # entries of the old diff that etc.tar does not hold

    def taken(self) -> List[Item]:
        return [i for i in self.items if i.action == TAKE]


def never_group(path: str) -> Optional[str]:
    for name, patterns in NEVER_GROUPS:
        if any(fnmatch.fnmatchcase(path, p) for p in patterns):
            return name
    return None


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


def _nm(path: str) -> bool:
    return path.endswith(".nmconnection")


def _shown(key: str, value: Optional[str]) -> str:
    if value is None:
        return UNSET
    return HIDDEN if _secret(key) else value


def _key_differences(path: str, a: Dict[Tuple[str, str], str], b: Dict[Tuple[str, str], str]) -> List[str]:
    """`section.key: old → new` for every key that differs, secrets hidden, the NetworkManager ids left out."""
    out = []
    for sk in sorted(set(a) | set(b)):
        if (_nm(path) and sk in NM_IGNORED) or a.get(sk) == b.get(sk):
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


def equal(path: str, old: EtcFile, new: EtcFile) -> bool:
    """Equal in content, mode and owner; NetworkManager profiles ignore their uuid and timestamp (7.6)."""
    if (old.kind, old.mode & 0o7777, old.uid, old.gid) != (new.kind, new.mode & 0o7777, new.uid, new.gid):
        return False
    if old.data == new.data:
        return True
    if _nm(path):
        a, b = _ini(old.data), _ini(new.data)
        if a is not None and b is not None:
            return {k: v for k, v in a.items() if k not in NM_IGNORED} == {k: v for k, v in b.items() if k not in NM_IGNORED}
    return False


def _directory_of(path: str, directories: Iterable[str]) -> Optional[str]:
    best = None
    for d in directories:
        if path.startswith(d + "/") and (best is None or len(d) < len(best)):
            best = d
    return best


def decide(old_diff: List[ConfigDiffEntry], fresh_diff: List[ConfigDiffEntry], old_files: Dict[str, EtcFile],
           fresh_files: Dict[str, EtcFile], switches: Optional[Dict[str, str]] = None, newer_image: bool = False,
           image_defaults: Optional[Set[str]] = None) -> EtcPlan:
    """The plan of 7.6. `old_files` are the entries of etc.tar, `fresh_files` those of the fresh reference (the
    files of the fresh /etc whose path is in the old diff); `switches` are the person's {path: take|keep};
    `image_defaults` the paths that exist under /usr/etc of the running image."""
    switches = switches or {}
    image_defaults = image_defaults or set()
    in_fresh = {e.path for e in fresh_diff if e.flag in "MA"}
    never: Dict[str, int] = {}
    deleted, missing, directories, candidates = [], [], [], []
    for e in old_diff:
        if e.flag == "D":
            deleted.append(e.path)
            continue
        group = never_group(e.path)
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
        old, new = old_files[e.path], fresh_files.get(e.path)
        if e.path not in in_fresh:
            default, reason, diffs = TAKE, "only the old system changed it", []
        elif new is not None and equal(e.path, old, new):
            default, reason, diffs = SKIP, "the same on both systems", []
        else:
            diffs = differences(e.path, old, new) if new is not None else ["absent on the fresh system"]
            if e.path in KNOWN_USER_SETTINGS:
                default, reason = TAKE, "a setting the person chose at installation"
            else:
                default, reason = KEEP, "changed on both systems; the fresh one is kept"
        items.append(Item(e.path, switches.get(e.path, default), default, reason, diffs,
                          overrides_default=newer_image and e.flag == "M" and e.path in image_defaults,
                          directory=_directory_of(e.path, directories)))
    return EtcPlan(items, never, deleted, directories, missing)


# --- the fresh reference, the plan and step B6 --------------------------------------------------------------

FRESH_DIR = "fresh-etc"  # in <pool>/.smartsnap-restore/ (7.6): kept after the restore, never deleted by the tool
STEP = "B6"


def _sum(f: EtcFile) -> Dict[str, Any]:
    return {"kind": f.kind, "sha256": f.sha256, "mode": f.mode & 0o7777, "uid": f.uid, "gid": f.gid}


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
            with open(self._path("config-diff.txt"), encoding="utf-8") as fh:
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
            atomic_write(self._path("config-diff.txt"), diff_text.encode(), 0o600)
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
    """The items numbered in the template: those with a choice between take and keep (7.6)."""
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
               booted_version: Optional[str]) -> Tuple[EtcPlan, Dict[str, EtcFile]]:
    """The plan of 7.6 from the bundle and the fresh reference; the old files are returned for the step."""
    old_diff = parse_config_diff(bundle.read_text("etc-diff.txt"))
    paths = [e.path for e in old_diff if e.flag in "MA"]
    with open(ctx.host.path(bundle.path("etc.tar")), "rb") as fh:
        old_files = read_tar(fh, set(paths))
    fresh_diff, fresh_files = Reference(ctx, progress).load_or_take(paths)
    newer = bundle.read_json("image.json").get("version") != booted_version
    defaults = {p for p in paths if os.path.lexists(ctx.host.path("/usr/etc/" + p))}
    plan = decide(old_diff, fresh_diff, old_files, fresh_files, switches, newer, defaults)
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
    lines = ["transfer /etc from the backup (7.6): %d taken, %d kept as on this system, %d the same on both, %d never "
             "transferred (%s)" % (len(taken), len(kept), len(same), never,
                                   ", ".join("%s %d" % (g, n) for g, n in sorted(plan.never.items())) or "none")]
    width = len(str(len(numbered)))
    for n, i in enumerate(numbered, 1):
        lines += _item_lines("%*d" % (width, n), i)
    for i in taken:
        if i not in numbered:
            lines += _item_lines(" " * width, i)
    for p in plan.deleted:
        lines.append("deleted on the old system, not acted on: %s" % p)
    for p in plan.missing:
        lines.append("in the old diff but not in etc.tar, not acted on: %s" % p)
    if numbered:
        lines.append("switch a file by its number at the question, or with --etc-take PATH or --etc-keep PATH "
                     "(relative to /etc)")
    return lines


def _item_lines(number: str, i: Item) -> List[str]:
    note = " (switched)" if i.action != i.default else ""
    flag = "; overrides the default of the newer image" if i.overrides_default and i.action == TAKE else ""
    lines = ["%s %s  %s: %s%s%s" % (number, i.action, i.path, i.reason, note, flag)]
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
        taken = plan.taken()
        aside = []
        for i in taken:
            live, kept = "/etc/" + i.path, "/etc/%s.before-restore.%s" % (i.path, stamp)
            if os.path.lexists(ctx.host.path(live)) and not os.path.lexists(ctx.host.path(kept)):
                ctx.runner.run(["cp", "-a", "--no-target-directory", live, kept], mutating=True)
                aside.append(kept)
        dirs = [d for d in plan.directories if any(i.path.startswith(d + "/") for i in taken)
                and not os.path.lexists(ctx.host.path("/etc/" + d))]
        members = dirs + [i.path for i in taken]
        if members:
            ctx.runner.run(["tar", *ETC_TAR_ATTRIBUTES, "--same-permissions", "-C", ctx.host.root, "--no-recursion",
                            "--null", "-T", "-", "-x", "-f", ctx.host.path(bundle.path("etc.tar"))],
                           input=b"".join(b"etc/" + m.encode() + b"\0" for m in members), text=False, mutating=True)
        if selinux_enabled(ctx):
            ctx.runner.run(["restorecon", "-R", "/etc"], mutating=True)
        return {"taken": [i.path for i in taken], "kept_aside": aside, "directories": dirs}

    def verify() -> bool:
        for i in plan.taken():
            now, want = live_file(ctx, i.path), old_files[i.path]
            if now is None or (now.kind, now.data, now.mode & 0o7777) != (want.kind, want.data, want.mode & 0o7777):
                return False
        if not selinux_enabled(ctx):
            return True
        res = ctx.runner.run(["restorecon", "-n", "-R", "-v", "/etc"], check=False)
        return res.returncode == 0 and not res.stdout.strip()

    return Step(STEP, lines, apply, verify)
