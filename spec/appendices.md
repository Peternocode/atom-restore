## Appendix A. Development machine

| Item | Value |
|---|---|
| Image | `bazzite-nvidia-open:stable`, 44.20261012.1 |
| Hardware | Lenovo, board `LNVNB161216`; 12 threads, 14 GiB RAM |
| System disk | `nvme0n1`: EFI, Windows (NTFS 158 GiB + recovery), `/boot` ext4, `nvme0n1p6` LUKS 315 GiB → btrfs |
| LUKS UUID / btrfs UUID | `b9b80d18-072c-45b0-b7c7-df942d5f3c1b` / `fb6940c7-716a-4e33-8975-a1384c9c7ae1` |
| Used space | 21 GiB of 316 GiB; `/var/lib/flatpak` 8.8 GiB (12 apps, 29 runtimes, all system-wide) |
| Tools | btrbk 0.32.7 in `/var/usrlocal/bin`; mbuffer absent (optional, only for progress display); Python 3.14, perl 5.42 |
| Virtualization | `/dev/kvm` accessible to the user; no QEMU on the host |

Findings to fix:

| # | Finding | Fix |
|---|---|---|
| 1 | fstab line for `/var/mnt/btr_pool` uses the LUKS UUID; the mount fails at boot, hidden by `nofail` | use the btrfs UUID |
| 2 | compression inactive on all mounts | Q9 |
| 3 | existing `btrbk.timer` (daily, `home` only, target under `/run/media`) | replaced by atom-restore units in M2 |
| 4 | the previous backup disk is unencrypted and is not used further; a different disk will be enrolled | `disk enroll` |
| 5 | an 8.6 GiB ISO sits in the project directory inside `home` and is in every snapshot | move to an excluded subvolume with the VM disks |

Device names are not stable: `sda` was the backup disk on 14 Nov and a different NTFS disk on 15 Nov. Only UUIDs are used.

## Appendix B. Decision log

The history before the decision log (ADR-0001, index `spec/DECISIONS.md`); new decisions are records there, and this table is not extended.

| Topic | Earlier position | Current position | Reason |
|---|---|---|---|
| Own program | not needed, units suffice | thin wrapper | no tool automates restore onto a fresh install |
| snapper | would need layering | present in image, still not used | `snbk` absent; `snbk restore` covers snapshots only |
| `var` on restore | take everything except automatically detected exceptions | lists and recipes; named directories only | classification is the riskiest part; little of `var` is irreplaceable |
| `lib/selinux` | ask the user | not a `var` matter | symlink to `/etc/selinux` |
| Image on restore | digest first, tag as fallback | tag of the build, checked against the recorded digest (2026-11-26) | the tag is readable and lives as long as the digest (3.5, measured); the digest proves the content. The first reason, "~90-day registry retention", did not hold for tagged builds |
| btrbk config | one file | local and send files | cleanup is skipped while a target is absent |
| Disk unlock | crypttab + mount unit | inside `atom-restore send` | one testable sequence; pattern could not be confirmed from documentation |
| Key for backup disk | key file on the system disk | key file plus passphrase slot | key file is lost together with the system disk |
| Capture location | `~/.system-backup` | `/var/home/.atom-restore/capture`, root-only | contains secrets; not tied to one user |
| Compression fault | caused by the fstab UUID error | `rootflags` | observed mount options |
| Choosing exclusions | catalog of known heavy locations proposed at installation | added by hand; one guard for Steam, `check` for reverted exclusions, measurement for the rest | the catalog solves a problem this machine does not have (Q15) |
| Bulky user files | one excluded "scratch" subvolume, also for VM disks | `~/NoBackup` without no-CoW; VM disks get their own no-CoW directory | no-CoW disables checksums and compression, which ISO images and downloads do not need |
| Incremental chain after restore | unknown | continues for `home`; full for `var` | btrbk README |
| What a backup is | an archive: hourly snapshots, `24h 14d 4w` on the SSD, `14d 8w 6m` on the disk, a change-rate budget (5.8) | a mirror (D9): one snapshot on the SSD, the newest plus `target_keep` days on the disk, history only as savepoints (5.9) | the user's model is "a copy of the folder": deleted data must not hang in history, least of all on the system disk; booting and login need only the latest state; the old spec is in `archive/` (2026-11-20) |
| Target retention minimum | `target_preserve_min no` | `target_preserve_min latest` | the daily schedule keeps the first snapshot of a day, so the newest data was not sent on plug-in; found on the first real `send` (E.16) |
| Choosing `/etc` files | the never-list of 7.6 only | never-list for always-wrong groups, plus a default per file from a comparison with the fresh system's own `config-diff` | the recorded diff has 79 non-decision files besides about a dozen decisions; a confirmation of 79 lines gets "yes" without reading |
| Where restore state lives | `/var/lib/atom-restore/state.json` | `<pool>/.atom-restore-restore/` | B7 exchanges `var`; state written to it after the snapshot would be lost; the pool top level is outside both exchanged subvolumes |
| Automatic comparison with a fresh install | rejected for `var` | accepted for `/etc` only | `/etc` has a ready reference (`config-diff`) and holds about a hundred small files; `var` holds gigabytes of state with no reference |

## Appendix C. Related tools and why none fits

| Tool | Covers | Missing |
|---|---|---|
| btrbk | snapshots, incremental transfer, retention | any restore; ostree awareness |
| snapper + snbk | snapshots, transfer, `snbk restore` of snapshots | no rollback for non-root subvolumes; nothing for `/etc`; `snbk` not in the image |
| Pika, Borg, Déjà Dup | file backup on atomic systems | atomic snapshots, reflinks, system state |
| atomic-backup | package and Flatpak lists, reinstall script | data, `/etc` |
| secureblue backup guide | layer model, `/etc` tar, selective `/var`, restore order | btrfs; automation |
| atomic-rollback | subvolume swap with verification | explicitly excludes atomic variants |

The ecosystem treats the OS as reproducible from the image and `/var` as opaque user data, and recommends file-level backup. What to carry over from `/var` to a new installation is specified nowhere; a general tool would have to answer that for arbitrary systems. atom-restore avoids the question by restoring from lists and taking named directories only.

## Appendix D. Sources

- btrbk README and FAQ: https://github.com/digint/btrbk ; source of 0.32.7 read locally (cleanup logic near line 7060)
- snbk(8): https://manpages.opensuse.org/Tumbleweed/snapper-backup/snbk.8.en.html
- OSTree and /var handling: https://ostreedev.github.io/ostree/var/
- bootc filesystem: https://bootc.dev/bootc/filesystem.html
- F36 change, `/var` on its own subvolume: https://www.spinics.net/lists/fedora-devel/msg296406.html
- SELinux policy store migration: https://fedoraproject.org/wiki/Changes/SELinuxPolicyStoreMigration
- Root mount options ignored on Atomic Desktops: https://discussion.fedoraproject.org/t/root-mount-options-are-ignored-in-fedora-atomic-desktops-42-and-later/148562 ; https://forge.fedoraproject.org/atomic-desktops/tracker/issues/72
- Bazzite image retention: https://github.com/ublue-os/bazzite ; https://universal-blue.discourse.group/t/is-there-a-way-to-download-older-version-of-bazzite/10397
- `/etc` backup practice: https://universal-blue.discourse.group/t/how-do-you-back-up-and-restore-etc/7455
- Bazzite partitioning and dual boot: https://docs.bazzite.gg/General/Installation_Guide/manual_partitioning/ ; https://docs.bazzite.gg/General/Installation_Guide/dual_boot_setup_guide/
- Notifications from system services: https://wiki.archlinux.org/title/Desktop_notifications
- secureblue backup guide: https://x144k.github.io/secureblue-backup
- atomic-backup: https://codeberg.org/solidc0re/atomic-backup
- atomic-rollback: https://github.com/PlasticRocket/atomic-rollback
- Offline backup with udev and systemd: https://blog.iohub.dev/building-a-reliable-offline-backup-system-with-udev-and-systemd/

