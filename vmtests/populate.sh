#!/bin/bash
# Data of the source VM (spec E.20), run as root inside the guest by vmtests/scenario.py. The part for phases A and B
# of `restore system`: the user's files with every kind of entry, the excluded subvolumes, a kernel argument.
# The parts for /etc (T-etc), var (7.5) and the containers follow with their steps.
set -euo pipefail

TOOL=${TOOL:-/var/tmp/smartsnap-dist/smartsnap}
U=tester
H=/var/home/$U

as_user() { runuser -u "$U" -- "$@"; }

# Documents and dotfiles: text, a binary, a sparse file, odd names, a private file, links, an ACL, a user xattr
as_user mkdir -p "$H/Documents/Отчёты 2026" "$H/.config/testapp" "$H/.var/app/org.kde.kcalc/config"
as_user sh -c "printf 'from the source machine\n' > '$H/Documents/note.txt'"
as_user sh -c "head -c 3145728 /dev/urandom > '$H/Documents/blob.bin'"
as_user truncate -s 64M "$H/Documents/sparse.img"
as_user sh -c "printf 'middle' | dd of='$H/Documents/sparse.img' bs=1 seek=33554432 conv=notrunc status=none"
as_user sh -c "printf 'кириллица и пробелы\n' > '$H/Documents/Отчёты 2026/итог года.txt'"
as_user sh -c "printf 'secret\n' > '$H/.config/testapp/token' && chmod 600 '$H/.config/testapp/token'"
as_user sh -c "printf '[General]\nmode=science\n' > '$H/.var/app/org.kde.kcalc/config/kcalcrc'"
as_user ln -sfn Documents/note.txt "$H/note-link"
as_user ln -sfn /nonexistent/target "$H/dangling-link"
as_user ln -f "$H/Documents/note.txt" "$H/Documents/note-hardlink.txt"
setfacl -m u:root:r "$H/Documents/note.txt"
as_user setfattr -n user.smartsnap.test -v present "$H/Documents/blob.bin"

# Proton saves next to the excluded game files
as_user mkdir -p "$H/.local/share/Steam/steamapps/compatdata/570/pfx/drive_c/users/steamuser"
as_user sh -c "printf 'save game\n' > '$H/.local/share/Steam/steamapps/compatdata/570/pfx/drive_c/users/steamuser/save.dat'"

# Excluded: a cache (CoW) and a VM directory (no-CoW), each with content that must not come back (B4)
as_user mkdir -p "$H/.cache/junk" "$H/VMs"
as_user sh -c "head -c 1048576 /dev/urandom > '$H/.cache/junk/blob'"
as_user sh -c "printf 'disk image\n' > '$H/VMs/disk.qcow2'"
"$TOOL" exclude add "$H/.cache" --yes
"$TOOL" exclude add "$H/VMs" --nocow --yes

# A kernel argument the fresh system does not have (A5); staged, so capture records it from `rpm-ostree kargs`
rpm-ostree kargs --append=smartsnap.test=1 >/dev/null
