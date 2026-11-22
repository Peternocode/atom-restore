### E.20 VM scenarios and test data (M5)

Decided 2026-11-21 (user). How the restore tests of 9.2 use the harness of E.19. The sections are filled in as M5 goes.

**Two roles, one base image.** Every machine is an overlay on the sealed base image (E.19): a qcow2 file that holds only the blocks the VM wrote, while everything else is read from `base.qcow2`; the overlay is deleted after the test, so every test starts from the untouched fresh installation.

| Role | What it is | How smartsnap gets there |
|---|---|---|
| **Source (A)** | the system that is backed up: an overlay, populated with the data set below, `install`, `disk enroll` of the second virtual disk, `savepoint create`, `send` | the harness copies the current `build/smartsnap` and the `btrbk` script (from the host's `/var/usrlocal/bin/btrbk`) into the VM; inside, `smartsnap install` places both as on a real machine (E.11) |
| **Target (B)** | the fresh system that is restored onto: a new overlay of the same base image, with A's backup disk attached | nothing is installed: as in 7.1 the disk is opened and `<mount>/smartsnap/smartsnap restore system` is run from it, the copy `send` keeps on the disk (4.2); a wrong file on the disk fails the test |

**"Replace the system disk, reinstall" (T-full) is a new overlay of the base image.** The base image is the result of the real installer (E.19), so a new overlay is the same fresh system without 20 minutes of installation per run. What differs from a real reinstallation: every overlay has the same partition, LUKS and btrfs UUIDs and the same `machine-id`, because it is the same installation. The restore (section 7) does not rely on the system disk's UUIDs; `machine-id` is never transferred (7.6).

**Another machine (T-other-machine)** is B with different SMBIOS values (`-smbios type=1,manufacturer=…,product=…,serial=…,uuid=…`); the Bluetooth address of the fake adapter in the data set does not exist on B either.

**Harness additions** (`tools/vm.py`, done 2026-11-21): `VM(name, backup=<disk>)` attaches the named backup disk `<disk>.qcow2`, which `discard` keeps (so A's disk survives A and goes to B) and `discard_backup` removes; `VM(name, smbios={...})` sets SMBIOS type 1; `put(local, remote)` copies a file in with `scp`; `install_build()` puts `build/smartsnap` and the host's `btrbk` into `/var/tmp/smartsnap-dist/` of the VM, as they lie on a backup disk; `reboot()` reboots in the same QEMU (the credentials stay) and waits for ssh on a new boot id. The journal receiver detaches with `setsid -f` and writes its own pid file (a `Popen` left running raised `ResourceWarning` in the tests).

**VM tests** live in `vmtests/` (`python3 -m unittest discover -s vmtests -v`), outside `tests/`, so that level 1 never starts a VM; they import `tools/vm.py`.

**Results.**

| Test | Date | Result |
|---|---|---|
| T-swap (`vmtests/test_swap.py`) | 2026-11-21 | passed in 88 s: pool top level mounted on tmpfs (`/run/tswap`; a mount point inside `var` would itself be exchanged), writable snapshots `home.restored` and `var.restored` with a marker, `mv -T --exchange` of both while mounted, `sync -f`; the names then pointed to the new ids and the old ones were under `.restored`; the running system still saw no marker; after `reboot()` both markers were visible, `findmnt` showed the new `subvolid`s, and the failed units were exactly those of the fresh system (E.19). Q4 |
| Phases A and B (`vmtests/test_restore.py`) | 2026-11-21 | passed in 7 minutes, unattended. Source: `prepare_source` (the pool mounted and in fstab as on the development machine, `install` from the build), `populate.sh` (the `home` part of the data set: about 400 entries with a sparse file, xattrs, an ACL, hard and dangling links, Cyrillic names, a mode-600 file, Proton saves, `.cache` and `VMs` excluded with junk inside, one kernel argument), `disk enroll` of `vdb`, the manifest of `/var/home/tester` (`vmtests/manifest.py`), `send` (2 full transfers). Target: the disk opened and mounted by hand, `restore system` from the disk with the answers on a pseudo-terminal (Python's `pty`: `script` is not in the image), reboot after phase A, phase B, reboot by hand in place of B9. Checked: the argument in `/proc/cmdline`; **no difference** from the source manifest outside the two excluded subvolumes; each of them a subvolume holding only `NOT-BACKED-UP.txt`; `restorecon -n` finds nothing to relabel; `home.before-restore.<time>` and `_btrbk_snap/home.<time>` exist; failed units are those of the fresh system. The runs before it found three faults: the first `send` of a fresh system failed because nothing created the snapshot directory (now `install`, E.11); the recreated subvolumes were `unlabeled_t` (now labelled by their final path, E.21); and the target runs the tool from the disk, so a change of the code needs a new source run, not only a new build |
| B6 and T-etc (`vmtests/test_restore.py`) | 2026-11-21 | passed in 7.3 minutes, unattended, on the `/etc` part of the data set (`populate.sh`, `scenario.prepare_target` for the profile on both systems): the plan takes the drop-ins, the rule, the directory with children and `locale.conf`, keeps the NM profile showing `ipv4.dns: 8.8.4.4; → (not set)` with the psk hidden, counts the never groups and lists the `D` entry; on the target the files have their mode and owner (`visudo -c` passes), the old `locale.conf` is kept aside, `hostname` is untouched, `restorecon -n` is clean, and after the reboot `vm.swappiness` is 30. **Found by the first run:** B6 took smartsnap's own units and udev rule, which started `send` at the reboot without the binary (in `/var/usrlocal`, written by C4): two failed units. Since then a never group of 7.6 |
| B7, T-var and T-ids (`vmtests/test_restore.py`) | 2026-11-22 | passed in 9.4 minutes, unattended, with the template of section 8 in B6 and B7: `lib/flatpak` (the fresh system's 7 GB, copied for real from the backup disk) and `usrlocal` taken by default, `lib/smartsnap-ids` added with `--var-take`; its account is 700 on the source and 701 on the target (`populate.sh`, `scenario.prepare_target`; 960 was taken in the image), and after the reboot its entries are 701, the root-owned file keeps 0; `var.before-restore.<ts>` kept |
| B9 and phase C without C3, C4 (`vmtests/test_restore.py`) | 2026-11-22 | passed in 10.9 minutes: the restore asks for the reboot after B8; after it, a third run verifies B9 by subvolume id, relabels what B7 took (C1; `restorecon -n` on it is then clean), skips C2 because `lib/flatpak` was taken, and prints the report |
| C4 and T-chain (`vmtests/test_restore.py`) | 2026-11-22 | passed in 12 minutes: the commands that phase C prints, run as printed: `install --enable-timers` from the disk, the disk closed, `disk adopt /dev/vdb` with the name typed (two key slots afterwards: the passphrase and the new key), then `send`: `home` incremental (`>>>`), `var` full (`***`), as 7.5 says |
| T-etc-fresh | 2026-11-21 | measured, not a pass/fail test: the fresh `ostree admin config-diff` of an overlay (103 entries) against the recorded one (`tests/fixtures/ostree-config-diff.txt`, 104). The comparison by the rules of 7.6 is in 7.6; Q14. Besides the recorded entries the fresh diff has six `A ssh/ssh_host_*` files: the harness's ssh (E.19) makes sshd generate host keys on the first boot, so a VM's `/etc` is not quite that of an untouched installation in this one place; on a source VM the same keys exist, so 7.6 compares them like any file present on both |

**NetworkManager profiles in the VM.** The fresh system with QEMU's user network keeps its wired connection in memory and writes no `Wired connection 1.nmconnection` (it is absent from the fresh diff). The T-etc case "a profile of the same name on both systems" therefore needs the data script to create the profile on the target too, before the restore, standing for "connected to the same network during the installation".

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
| `var` | `lib/bluetooth/<MAC>/…` (fake), `usrlocal/bin/hello.sh` | 7.5: taken by default; Bluetooth offered on the same machine only (T-other-machine); `usrlocal` |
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
