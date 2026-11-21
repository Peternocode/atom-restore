### E.20 VM scenarios and test data (M5)

Decided 2026-11-21 (user). How the restore tests of 9.2 use the harness of E.19. Nothing here is implemented yet; the sections are filled in as M5 goes.

**Two roles, one base image.** Every machine is an overlay on the sealed base image (E.19): a qcow2 file that holds only the blocks the VM wrote, while everything else is read from `base.qcow2`; the overlay is deleted after the test, so every test starts from the untouched fresh installation.

| Role | What it is | How smartsnap gets there |
|---|---|---|
| **Source (A)** | the system that is backed up: an overlay, populated with the data set below, `install`, `disk enroll` of the second virtual disk, `savepoint create`, `send` | the harness copies the current `build/smartsnap` and the `btrbk` script (from the host's `/var/usrlocal/bin/btrbk`) into the VM; inside, `smartsnap install` places both as on a real machine (E.11) |
| **Target (B)** | the fresh system that is restored onto: a new overlay of the same base image, with A's backup disk attached | nothing is installed: as in 7.1 the disk is opened and `<mount>/smartsnap/smartsnap restore system` is run from it, the copy `send` keeps on the disk (4.2); a wrong file on the disk fails the test |

**"Replace the system disk, reinstall" (T-full) is a new overlay of the base image.** The base image is the result of the real installer (E.19), so a new overlay is the same fresh system without 20 minutes of installation per run. What differs from a real reinstallation: every overlay has the same partition, LUKS and btrfs UUIDs and the same `machine-id`, because it is the same installation. The restore (section 7) does not rely on the system disk's UUIDs; `machine-id` is never transferred (7.6).

**Another machine (T-other-machine)** is B with different SMBIOS values (`-smbios type=1,manufacturer=…,product=…,serial=…,uuid=…`); the Bluetooth address of the fake adapter in the data set does not exist on B either.

**Harness additions** (`tools/vm.py`): copy files into a running VM (`scp` with the harness key); attach a named backup disk to an overlay of another name, so that A's disk survives A and goes to B; SMBIOS type 1 values per VM.

**Data set of the source** (about 100 MB of own data; each item names what checks it). Written by a script, together with a **manifest of the expected state**: path, type, sha256, size, mode, owner and group by name, xattrs, symlink target, and for every item whether it must be present, absent, or present and empty after the restore. The tests compare the restored system with the manifest, not with what the code says (E.15).

| Category (2.4, 3.3) | Data | Checked by |
|---|---|---|
| Documents and dotfiles in `home` | about 50 files: text, a binary of a few MB, a sparse file, names with spaces and Cyrillic, mode 600, symlinks (one dangling), a hard link, an ACL, a user xattr | B1–B5, manifest |
| Application settings | `~/.var/app/org.kde.kcalc/…` (the app is in the base image) and `~/.config/…` | manifest |
| Proton saves | `~/.local/share/Steam/steamapps/compatdata/<id>/pfx/…`, a few files | in the snapshots next to the exclusions |
| Excluded | `~/.cache` and `steamapps/common` as nested subvolumes with throw-away files; `~/NoBackup`; a VM directory with no-CoW | B4: empty subvolumes with flags, owner and `NOT-BACKED-UP.txt`, no throw-away file restored (T-exclude-guard) |
| Rootless container | `podman` as `tester`: a busybox image (about 2 MB) and a named container | moves with `home`; C3 prints its recipe |
| Rootful container | the same as root, in `/var/lib/containers` | 7.5 `lib/containers`; T-full: it starts |
| System Flatpak | one small application that the base image lacks, on a runtime it has (a few MB) | C2 installs what is missing from the list |
| `var` on request | `lib/bluetooth/<MAC>/…` (fake), `usrlocal/bin/hello.sh` | 7.5: Bluetooth offered on the same machine only (T-other-machine); `usrlocal` |
| System UID | a directory in a selected part of `var` owned by a system user whose numeric id is deliberately shifted | T-ids |
| `/etc` | one entry per row of the 7.6 tables, as T-etc lists them: drop-ins in `sudoers.d` and `sysctl.d` and a udev rule (only on the old system: take); a changed `locale.conf` (known user setting: take); an NM profile with `ipv4.dns` and a `psk` that exists on both systems (keep the new one, `psk` hidden); `fstab` and `hostname` (never); a directory with children; a `D` entry | T-etc |
| Kernel argument | one harmless option added with `rpm-ostree kargs --append` | A5 |
| Savepoint | `savepoint create` before the last `send` | `restore system --date` selects it |

**Not in the VM tests**, both because of size: **A4** (layered packages: against the goal "no layered packages" of 2.1, and layering downloads hundreds of MB), checked by a unit test on a recorded `rpm-ostree status`; **A3** (rebase to another version: a download of the whole image, gigabytes). A and B run the same version, so A3 must report that nothing is needed. Network (the NAT of QEMU) is used only for busybox and the one Flatpak.

**Space** (measured on a fresh overlay, 2026-11-21: the pool uses 13.1 GB; `/var` 7.3 GB, of it `/var/lib/flatpak` 7.2 GB, 36 entries copied from the ISO by the installer, mostly runtimes; `/var/home` 238 MB). The size of a run is set by the fresh system's `var`, not by the data set; reducing it by removing Flatpaks on A is not done, because the fresh system with them is the realistic case.

| What | Size |
|---|---|
| base image | 14 GB, shared by all runs |
| overlay of A | about 0.5–1 GB |
| backup disk | about 7.5–8 GB (first `send` is full: `home` about 0.4 GB, `var` 7.3 GB; Flatpak objects compress poorly); later sends are megabytes |
| overlay of B | about 0.5 GB, or about 8 GB when `lib/flatpak` is taken (7.5 copies it for real: the source is on another file system) |

A T-full run therefore needs about 9–17 GB beyond the base image, all deleted with the overlays.
