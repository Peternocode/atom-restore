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
`btrbk resume` with deleted subvolumes, written from the btrbk 0.32.7 source; no real run has deleted one yet).
Recorded on 2026-11-16, the first real `send`: `btrbk-resume-first.txt`, `btrbk-resume-noaction.txt`.
Recorded on 2026-11-20 (M3.5): `btrfs-du-savepoint.txt`, `btrfs filesystem du -s --raw` of a savepoint ten minutes old.

Golden files of the formats on the backup disk (M10, 2026-11-26, spec E.2): `disk-format-1/`, written by
smartsnap's own writers from fixed inputs; never written again to make a test pass. Inputs that once crashed a
reader: `fuzz-cases/<reader>/` (spec E.15).

Recorded on the base VM image (the fresh installation of E.19) on 2026-11-21, as root over ssh: `fresh-fstab`,
`fresh-kargs.txt` (`rpm-ostree kargs`), `fresh-rpm-ostree-status.json`, `fresh-config-diff.txt`
(`ostree admin config-diff`, 103 entries; the `ssh/ssh_host_*` entries come from the harness, E.20),
`fresh-findmnt-sysroot.txt` (`findmnt -n -o SOURCE,UUID --nofsroot /sysroot`; `/` itself is composefs),
`fresh-findmnt-pool.json` (`findmnt -J -M /var/mnt/btr_pool` after `mount -o subvolid=5`; unmounted it exits 1
with no output), `fresh-btrfs-subvolume-list.txt`.
Recorded on the base VM image on 2026-11-28 (M13 step 3), as root over ssh: `fresh-semanage-export.txt`
(`semanage export` of the fresh installation: it has local booleans of its own), and `semanage-export.txt`, the same
after `setsebool -P virt_use_nfs 1` and `semanage fcontext -a -t httpd_sys_content_t '/srv/www(/.*)?'` (a local
file context added); `semanage import` of it without the `-D` lines exited 0 and changed nothing more.
Recorded on a fresh Fedora Kinoite 44.1.7 (M9, 2026-11-26), installed from `Fedora-Kinoite-ostree-x86_64-44-1.7.iso` into the VM with encryption, the user `tester` made by its first-boot setup, sealed and booted once as an overlay, as root over ssh, the same commands as the `fresh-*` files: `kinoite-config-diff.txt` (94 entries; the `ssh/ssh_host_*` entries come from the harness), `kinoite-rpm-ostree-status.json` (an ostree branch, no container image: Q26), `kinoite-kargs.txt`, `kinoite-fstab`, `kinoite-findmnt-sysroot.txt`, `kinoite-btrfs-subvolume-list.txt`.
Also on the base VM image, 2026-11-21: `btrfs-subvolume-show-home.txt` (the `home` subvolume of the fresh
system) and `btrfs-subvolume-show-received.txt` (a `home` snapshot after `btrfs send | btrfs receive` on the same
file system, `Received UUID` set, `Flags: readonly`), `btrfs-property-ro.txt` (`btrfs property get -ts … ro`).
