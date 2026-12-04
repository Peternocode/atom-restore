#!/bin/bash
# Check `atom-restore disk enroll` end to end on a throw-away loop device. No real disk is touched.
#
#   sudo tools/loop-test.sh
#
# It makes a 2 GiB sparse file, attaches it as a loop device, enrolls it with a temporary
# configuration, then checks with cryptsetup and btrfs what the command produced. Whatever happens,
# it detaches the device and removes the file and the key file it caused.
#
# What it cannot avoid touching: /etc/atom-restore/keys/<uuid>.key and /etc/udev/rules.d/90-atom-restore.rules
# (enroll writes both at fixed paths). The cleanup removes the key and runs `atom-restore install`, which
# writes the rule again from your real configuration.
set -u

TOOL=${TOOL:-/usr/local/bin/atom-restore}
PASS_TEXT='correct horse battery staple'
fails=0
ok()   { printf '  ok    %s\n' "$1"; }
bad()  { printf '  FAIL  %s\n' "$1"; fails=$((fails + 1)); }
check() { # check "what" command...
    local what=$1; shift
    if "$@" >/dev/null 2>&1; then ok "$what"; else bad "$what"; fi
}

if [ "$(id -u)" -ne 0 ]; then echo "run with sudo"; exit 2; fi
[ -x "$TOOL" ] || { echo "$TOOL is not installed (python3 tools/build.py && sudo build/atom-restore install)"; exit 2; }

work=$(mktemp -d /var/tmp/atom-restore-loop.XXXXXX)
img=$work/disk.img
cfg=$work/config.json
pass=$work/pass
mnt=$work/mnt
dev=""; uuid=""
# shellcheck disable=SC2329  # run by the trap below, which shellcheck does not follow
cleanup() {
    echo "cleanup:"
    mountpoint -q "$mnt" 2>/dev/null && umount "$mnt"
    [ -e /dev/mapper/atom-restore-looptest ] && cryptsetup close atom-restore-looptest
    [ -e /dev/mapper/atom-restore-enroll ] && cryptsetup close atom-restore-enroll
    [ -n "$dev" ] && losetup -d "$dev"
    [ -n "$uuid" ] && rm -f "/etc/atom-restore/keys/$uuid.key"
    rm -rf "$work"
    "$TOOL" install >/dev/null 2>&1 && echo "  the udev rule was written again from the real configuration"
}
trap cleanup EXIT

truncate -s 2G "$img"
dev=$(losetup --find --show "$img") || { echo "no loop device"; exit 2; }
case "$dev" in /dev/loop*) ;; *) echo "refusing: $dev is not a loop device"; exit 2;; esac
printf '{"format": 1, "user": "%s"}\n' "${SUDO_USER:-root}" > "$cfg"
printf '%s' "$PASS_TEXT" > "$pass"; chmod 600 "$pass"
mkdir -p "$mnt"
echo "device: $dev (image $img)"

echo "1. dry run changes nothing:"
"$TOOL" --config "$cfg" disk enroll "$dev" --dry-run | sed 's/^/     /'
check "the device is still blank" test -z "$(blkid -o value -s TYPE "$dev")"

echo "2. a wrong confirmation is refused:"
out=$("$TOOL" --config "$cfg" disk enroll "$dev" --passphrase-file "$pass" </dev/null 2>&1); rc=$?
check "exit code 4" test "$rc" -eq 4
check "still blank" test -z "$(blkid -o value -s TYPE "$dev")"
phrase=$(printf '%s\n' "$out" | sed -n 's/.*type exactly: //p')
echo "   (the tool asks for: '$phrase')"

echo "3. enroll:"
printf '%s\n' "$phrase" | "$TOOL" --config "$cfg" disk enroll "$dev" --passphrase-file "$pass" --name looptest | sed 's/^/     /'
uuid=$(cryptsetup luksUUID "$dev" 2>/dev/null)
check "the device is LUKS" test "$(blkid -o value -s TYPE "$dev")" = crypto_LUKS
dump=$(cryptsetup luksDump "$dev" 2>&1)
check "LUKS version 2" grep -q 'Version:.*2' <<<"$dump"
check "two key slots are used" test "$(grep -cE '^ *[0-9]+: luks2' <<<"$dump")" -eq 2
check "label atom-restore-backup" grep -q 'Label:.*atom-restore-backup' <<<"$dump"
check "the key file exists, mode 0400, 64 bytes" test "$(stat -c '%a %s' "/etc/atom-restore/keys/$uuid.key")" = "400 64"
check "nothing left open" test ! -e /dev/mapper/atom-restore-enroll
check "nothing left mounted" test -z "$(findmnt -n -S /dev/mapper/atom-restore-enroll)"
check "the configuration names the disk" grep -q "\"luks_uuid\": \"$uuid\"" "$cfg"
check "the udev rule names the disk" grep -q "$uuid" /etc/udev/rules.d/90-atom-restore.rules

echo "4. the disk opens with the passphrase and with the key file, and holds what it should:"
check "passphrase opens slot 0" cryptsetup open --test-passphrase --key-file "$pass" "$dev"
check "key file opens slot 1" cryptsetup open --test-passphrase --key-file "/etc/atom-restore/keys/$uuid.key" "$dev"
cryptsetup open --key-file "/etc/atom-restore/keys/$uuid.key" "$dev" atom-restore-looptest \
    && mount -o ro /dev/mapper/atom-restore-looptest "$mnt"
check "btrfs labelled atom-restore-backup" test "$(btrfs filesystem label "$mnt" 2>/dev/null)" = atom-restore-backup
check "marker names this disk" grep -q "\"luks_uuid\": \"$uuid\"" "$mnt/.atom-restore-target"
check "layout: bazzite_home bazzite_var atom-restore README.txt" test -d "$mnt/bazzite_home" -a -d "$mnt/bazzite_var" -a -d "$mnt/atom-restore" -a -f "$mnt/README.txt"
umount "$mnt"; cryptsetup close atom-restore-looptest

echo "5. enrolling it again is refused (it is in the configuration now):"
printf '%s\n' "$phrase" | "$TOOL" --config "$cfg" disk enroll "$dev" --passphrase-file "$pass" >/dev/null 2>&1; rc=$?
check "exit code 3" test "$rc" -eq 3

echo
if [ "$fails" -eq 0 ]; then echo "ALL CHECKS PASSED"; else echo "$fails CHECK(S) FAILED"; fi
exit "$fails"
