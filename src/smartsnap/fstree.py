"""Comparing two directory trees: names, types, sizes, times, modes, owners, links and xattrs.

What `exclude add` checks before it exchanges a directory with its copy (spec E.9), and what a restore will
check after it replaced one (7.2); and the size of a tree as `du` counts it (the sizes of the list,
E.23). Standard library only; knows nothing else of the package.
"""
from __future__ import annotations

import os
import stat as statmod
from typing import Any, Dict, List, Tuple


def walk_tree(root: str) -> Dict[str, str]:
    """{path relative to `root`: full path} of everything below it, and of `root` itself under the empty name.
    Symbolic links are listed and not followed."""
    out = {"": root}
    stack = [""]
    while stack:
        rel = stack.pop()
        with os.scandir(os.path.join(root, rel) if rel else root) as it:
            for e in it:
                r = os.path.join(rel, e.name) if rel else e.name
                out[r] = e.path
                if e.is_dir(follow_symlinks=False):
                    stack.append(r)
    return out


def allocated(root: str) -> int:
    """The bytes `root` occupies, as `du -sx` counts them (ADR-0070): allocated blocks, a hard link once, nothing
    below a mount point or a nested subvolume (another device number). 0 when `root` does not exist."""
    try:
        top = os.lstat(root)
    except OSError:
        return 0
    seen, total, stack = set(), top.st_blocks * 512, [root] if statmod.S_ISDIR(top.st_mode) else []
    while stack:
        try:
            with os.scandir(stack.pop()) as it:
                entries = list(it)
        except OSError:
            continue
        for e in entries:
            try:
                st = e.stat(follow_symlinks=False)
            except OSError:
                continue
            if st.st_dev != top.st_dev or (st.st_nlink > 1 and (st.st_dev, st.st_ino) in seen):
                continue
            if st.st_nlink > 1:
                seen.add((st.st_dev, st.st_ino))
            total += st.st_blocks * 512
            if statmod.S_ISDIR(st.st_mode):
                stack.append(e.path)
    return total


def _xattrs(path: str) -> Dict[str, bytes]:
    try:
        return {n: os.getxattr(path, n, follow_symlinks=False) for n in os.listxattr(path, follow_symlinks=False)}
    except OSError:
        return {}


def describe(path: str, rel: str) -> Dict[str, Any]:
    st = os.lstat(path)
    kind = statmod.S_IFMT(st.st_mode)
    info: Dict[str, Any] = {"type": kind, "mode": statmod.S_IMODE(st.st_mode), "uid": st.st_uid, "gid": st.st_gid,
                            "xattrs": _xattrs(path)}
    if statmod.S_ISREG(kind):
        info["size"] = st.st_size
        info["mtime_ns"] = st.st_mtime_ns
    elif statmod.S_ISLNK(kind):
        info["target"] = os.readlink(path)  # a symlink's own time is not compared
    elif statmod.S_ISDIR(kind):
        if rel:  # the top directory's time is set by the creation of the subvolume, not by the copy
            info["mtime_ns"] = st.st_mtime_ns
    elif statmod.S_ISCHR(kind) or statmod.S_ISBLK(kind):
        info["rdev"] = st.st_rdev
    return info


def compare_trees(a: str, b: str, limit: int = 20, ignore: Tuple[str, ...] = ()) -> List[str]:
    """Differences between two directory trees: names, types, sizes, times, modes, owners, links, xattrs; the keys
    of `describe` named in `ignore` are not compared (B7 checks the owners by name, 7.5)."""
    ta, tb = walk_tree(a), walk_tree(b)
    diffs = ["only in the original: %s" % r for r in sorted(set(ta) - set(tb))]
    diffs += ["only in the copy: %s" % r for r in sorted(set(tb) - set(ta))]
    for rel in sorted(set(ta) & set(tb)):
        da, db = describe(ta[rel], rel), describe(tb[rel], rel)
        for key in sorted((set(da) | set(db)) - set(ignore)):
            if da.get(key) != db.get(key):
                diffs.append("%s: %s differs" % (rel or ".", key))
    if len(diffs) > limit:
        diffs = diffs[:limit] + ["... and %d more" % (len(diffs) - limit)]
    return diffs
