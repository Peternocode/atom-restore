#!/bin/bash
# Data of the source VM (spec E.20), run as root inside the guest by vmtests/scenario.py. The part for phases A and B
# of `restore system`: the user's files with every kind of entry, the excluded subvolumes, a kernel argument.
# /etc for B6 (T-etc, 7.6), var for B7 (T-var, T-ids, 7.5), a system Flatpak, a Bluetooth directory and the two
# containers of T-full and T-other-machine.
set -euo pipefail

TOOL=${TOOL:?set by scenario.populate}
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

# /etc (T-etc, E.20): one entry per row of 7.6. Only on this system, so taken: a sudoers drop-in, a sysctl drop-in, a
# udev rule, and a directory with children (mode 0750). An installer setting changed: locale.conf (taken). An NM
# profile that the target has too, there without the DNS server (the backup's is taken, the plan shows the DNS and
# hides the psk). The identity: hostname, taken on the same machine only (ADR-0061). Never: fstab, which
# prepare_source changed. The D entry is in the base image already (E.20).
install -m 0440 /dev/stdin /etc/sudoers.d/90-smartsnap-test <<<'tester ALL=(root) NOPASSWD: /usr/bin/true'
install -m 0644 /dev/stdin /etc/sysctl.d/90-smartsnap-test.conf <<<'vm.swappiness = 30'
install -m 0644 /dev/stdin /etc/udev/rules.d/90-smartsnap-test.rules <<<'# smartsnap T-etc: a rule that matches nothing'
install -d -m 0750 /etc/smartsnap-test.d /etc/smartsnap-test.d/sub
install -m 0640 /dev/stdin /etc/smartsnap-test.d/a.conf <<<'a = 1'
install -m 0644 /dev/stdin /etc/smartsnap-test.d/sub/b.conf <<<'b = 2'
sed -i 's/^LANG=.*/LANG=en_GB.UTF-8/' /etc/locale.conf
nmcli connection add type wifi con-name smartsnap-test ifname '*' ssid SmartsnapTestNet connection.autoconnect no \
    wifi-sec.key-mgmt wpa-psk wifi-sec.psk source-secret-psk ipv4.dns 8.8.4.4 >/dev/null
hostnamectl set-hostname smartsnap-source

# var (T-var, T-ids, E.20): a script in usrlocal (offered, taken by default) and a directory that is not offered
# (taken with --var-take), owned by a system account that the target has under another number (scenario.ID_*).
install -D -m 0755 /dev/stdin /var/usrlocal/bin/hello.sh <<<'echo hello from the backup'
useradd --system --uid 700 --user-group --no-create-home smartsnap-ids
install -d -m 0750 -o smartsnap-ids -g smartsnap-ids /var/lib/smartsnap-ids /var/lib/smartsnap-ids/sub
install -m 0640 -o smartsnap-ids -g smartsnap-ids /dev/stdin /var/lib/smartsnap-ids/state <<<'state'
install -m 0644 -o root -g smartsnap-ids /dev/stdin /var/lib/smartsnap-ids/sub/root-owned <<<'root'

# A directory of its own for T-resume to kill a copy in (taken with --var-take; ADR-0010): 4000 files of 128 KiB,
# so the copy lasts long enough to be caught, of zeros, so the backup disk (zstd) holds little of it.
install -d -m 0755 /var/lib/smartsnap-resume
for i in $(seq 4000); do head -c 131072 /dev/zero > "/var/lib/smartsnap-resume/f$i"; done

# A directory that belongs to this machine's hardware (T-other-machine, 7.5): offered and taken on the same machine, not
# offered on another one. The name is the address of a Bluetooth adapter that does not exist here.
install -D -m 0644 /dev/stdin /var/lib/bluetooth/AA:BB:CC:DD:EE:FF/settings <<<'[General]'

# A system Flatpak that the base image lacks, on a runtime it has (T-full: C2 installs it when lib/flatpak is not taken),
# from a repository on this machine: the VM has no network (E.15)
REPO="$FLATPAK_REPO" bash "$LOCAL_FLATPAK" --system
flatpak install --system -y --noninteractive smartsnap-test org.smartsnap.Hello >/dev/null

# The containers (T-full): a busybox image and one created container each, as root (var/lib/containers, 7.5) and as the
# user (in home, so it moves with it). Created, not running: the test starts them on the restored system.
podman load -q <"$BUSYBOX" >/dev/null  # fetched once on the host (tools/vm.py fetch), not pulled: no network
podman create --name smartsnap-root busybox sleep 3600 >/dev/null
loginctl enable-linger "$U"
until [ -d "/run/user/$(id -u "$U")" ]; do sleep 1; done
rootless() { (cd "$H" && runuser -u "$U" -- env XDG_RUNTIME_DIR="/run/user/$(id -u "$U")" "$@"); }  # not from root's directory
rootless podman load -q <"$BUSYBOX" >/dev/null
rootless podman create --name smartsnap-user busybox sleep 3600 >/dev/null
