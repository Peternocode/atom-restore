"""The state of a directory tree as JSON (spec E.20), run inside the guest as root: `python3 -I manifest.py DIR`.

For every entry below DIR: type, mode, owner and group by name (a number when there is no account), size, sha256
of regular files, the target of symlinks, xattrs (with the SELinux label left out: it is set by the system, not by
the data), the allocated blocks of sparse files, and whether the entry is the root of a subvolume (inode 256 on
btrfs). Standard library only, Python 3.9.

`--labels` keeps the SELinux label, and `--xdev` does not descend into another filesystem or subvolume (it lists
its root): the observation of two installations (M13 step 2, E.20) compares `/etc` and `/var` with their labels.
"""
import grp
import hashlib
import json
import os
import pwd
import stat
import sys


def owner(uid):
    try:
        return pwd.getpwuid(uid).pw_name
    except KeyError:  # the sub-ids of rootless containers have no account
        return str(uid)


def group(gid):
    try:
        return grp.getgrgid(gid).gr_name
    except KeyError:
        return str(gid)


def entry(path, labels=False):
    st = os.lstat(path)
    e = {"mode": stat.S_IMODE(st.st_mode), "owner": owner(st.st_uid), "group": group(st.st_gid)}
    if stat.S_ISLNK(st.st_mode):
        e.update(type="link", target=os.readlink(path))
        return e
    if stat.S_ISDIR(st.st_mode):
        e.update(type="dir", subvolume=st.st_ino == 256)
    elif stat.S_ISREG(st.st_mode):
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        e.update(type="file", size=st.st_size, sha256=h.hexdigest(), sparse=st.st_blocks * 512 < st.st_size,
                 links=st.st_nlink)
    else:
        e.update(type="other")
    xattrs = {}
    for name in os.listxattr(path, follow_symlinks=False):
        if labels or name != "security.selinux":
            xattrs[name] = os.getxattr(path, name, follow_symlinks=False).hex()
    if xattrs:
        e["xattrs"] = xattrs
    return e


def main(argv):
    labels, xdev = "--labels" in argv, "--xdev" in argv
    root = [a for a in argv if not a.startswith("--")][0]
    device = os.lstat(root).st_dev
    out = {}
    for dirpath, dirnames, filenames in os.walk(root):
        for name in sorted(dirnames) + sorted(filenames):
            full = os.path.join(dirpath, name)
            out[os.path.relpath(full, root)] = entry(full, labels)
        if xdev:
            dirnames[:] = [d for d in dirnames if os.lstat(os.path.join(dirpath, d)).st_dev == device]
        dirnames.sort()
    json.dump(out, sys.stdout, indent=1, sort_keys=True)


if __name__ == "__main__":
    main(sys.argv[1:])
