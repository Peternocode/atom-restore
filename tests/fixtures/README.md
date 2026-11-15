# Fixtures

Recorded on the development machine on 2026-11-15 (real output):
`rpm-ostree-status.json`, `rpm-ostree-kargs.txt`, `flatpak-*.txt`, `lsblk.json`,
`findmnt-btrfs.json`, `fstab`, `usr-lib-passwd`, `usr-lib-group`, `etc-passwd`,
`etc-group`, `bluetoothctl-list.txt`, `btrfs-subvolume-list.txt` (no nested subvolumes),
`ostree-config-diff.txt` (104 entries; one Wi-Fi profile name replaced by `HomeWifi`).

Synthetic, written by hand in the documented output format (the commands need root;
replace with a recording when the user supplies one):
`btrfs-subvolume-list-nested.txt` (a layout
with nested subvolumes, for tests; stays synthetic), `lsattr-*.txt`, `btrbk-summary.txt` (the "Backup Summary" of
`btrbk resume`, written from the btrbk 0.32.7 source; replace with a recording from the first real `send`).
