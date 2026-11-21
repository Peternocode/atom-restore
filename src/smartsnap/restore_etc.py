"""Step B6 of `restore system`: transferring `/etc` (spec 7.6, E.21).

The old system's `config-diff` and `etc.tar` (from the bundle) are compared with the fresh system's own diff and
files, and every changed file of the old system gets a default: take it, keep the fresh one, or skip it when both
are equal. A few groups are never transferred. This part decides; it reads nothing and changes nothing.
"""
from __future__ import annotations

import configparser
import dataclasses
import difflib
import fnmatch
import hashlib
import tarfile
from typing import IO, Dict, Iterable, List, NamedTuple, Optional, Set, Tuple

from .parsers import ConfigDiffEntry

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

