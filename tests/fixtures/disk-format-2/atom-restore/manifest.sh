#!/bin/sh
# The manifest of a directory tree, by standard tools only (atom-restore, ADR-0088), format 1.
#   sh manifest.sh DIR > FILE      every entry of DIR, not entering another file system or subvolume
#   diff FILE1 FILE2               no output: the two trees are the same
# Each part is sorted by path: entries (path type mode owner group), the targets of links, the sha256 of each
# file, the extended attributes of each entry (ACLs and SELinux labels among them). Times are not listed.
set -eu
cd "$1"
export LC_ALL=C
echo "## atom-restore manifest 1"
echo "## entries: path type mode owner group"
find . -xdev -printf '%p %y %#m %u %g\n' | sort
echo "## links: path -> target"
find . -xdev -type l -printf '%p -> %l\n' | sort
echo "## sha256"
find . -xdev -type f -print0 | sort -z | xargs -0 -r sha256sum --
echo "## xattrs"
find . -xdev -print0 | sort -z | xargs -0 -r getfattr -h -d -m - --
