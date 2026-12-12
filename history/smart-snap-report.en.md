# btrbk smart snap: design report

**Date:** 14–15 November 2026
**System:** Bazzite `bazzite-nvidia-open:stable`, version `44.20261012.1`, Lenovo laptop (`LNVNB161216`), btrfs on top of LUKS on `nvme0n1p6`
**Source materials:** `Btrfs авто снапшоты` (btrbk guide), `../Amnezia+distrobox/distrobox assemble.txt` (rootful container for AmneziaVPN)

---

## 1. Goals

1. Get the **most complete possible** backup of the Bazzite state: user data, system state (containers, Flatpak and so on) and the system's own settings.
2. Be able to **restore that state on a fresh installation** using the snapshots and a program stored on the external disk.
3. Make the backup **"smart"**: run it on events (disk plugged in, schedule, failures), not only by the clock, and report problems.
4. Do not modify the OS image (no layered packages) and, where possible, do not reinvent the wheel.

## 2. Tasks

1. Analyse the existing btrbk guide and find its gaps.
2. Understand where each kind of state is physically stored on Bazzite and how to protect it.
3. Survey the actual btrfs layout on this machine.
4. Justify the choice of btrfs snapshots over file archives.
5. Decide what to do with `/etc` and the OS image, which are not part of the subvolume snapshots.
6. Determine how to exclude heavy data that is easy to download again (Steam games).
7. Study similar tools and ready-made programs and take proven techniques from them.
8. Design a CLI program for full restore, including automatic selection of what to carry over from `var`.
9. Draw up the final work plan.

---

## 3. Initial state

### 3.1. The btrbk guide

- btrbk and mbuffer are installed into `/usr/local/bin` (in fact `/var/usrlocal`); the image is not changed.
- The btrfs root (`subvolid=5`) is mounted at `/var/mnt/btr_pool`; snapshots are kept in `_btrbk_snap`.
- Only `home` is snapshotted. 3 days are kept locally; on the external disk `/run/media/pedro/Backup/bazzite_home`, 14 days and 4 weeks.
- It runs once a day through a systemd timer with `Persistent=true`.
- One-time safeguard: a backup of the LUKS header and the partition table on a USB stick.
- The feedback on the guide notes that a rollback procedure is missing; rollback, the LUKS header and running on USB connection are listed as the next topics.

### 3.2. The AmneziaVPN note

- AmneziaVPN 5.x runs in a **rootful** distrobox `vpn-root` (Ubuntu 24.04, `--init`, systemd, `NET_ADMIN`, `/dev/net/tun`).
- The container is stored in `/var/lib/containers`, while the profiles and the launcher are in `/home`.
- DNS `8.8.4.4` is set on the host through `nmcli`, that is, in `/etc/NetworkManager`.
- It follows that on a complex system the state lives not only in `home`. This is the main argument for a full backup.

---

## 4. Work history and decisions made

This section is written in the order of the discussion. Erroneous statements that were corrected are marked explicitly.

### 4.1. Review of the concept
- The guide's principle is sound: rpm-ostree protects the OS, the backup protects the data; two circuits — local snapshots and a copy on the external disk.
- The main weakness: it runs **by the clock**, while the external disk is connected **at random times**. Hence the idea of a "smart" run on events.
- Gaps found: the external disk is mounted only in the user session; system Flatpaks and rootful containers are not in `home`; infrequent snapshots; the disk is not encrypted; there is no restore procedure; there are no failure notifications.

### 4.2. Are we reinventing the wheel
- The guide itself invents nothing: it configures the existing btrbk.
- Ready-made tools for creating backups already exist: btrbk, snapper + snbk, Pika Backup. Snapper would have to be layered on Bazzite, and Timeshift does not fit the layout.
- Preliminary conclusion: a program of our own is not needed, systemd units are enough. It was revised later (section 4.11).

### 4.3. State outside `home`
- State is divided into layers: OS image, `/etc`, `/var`, `home`.
- Initially I assumed there was no separate `var` subvolume, as in standard Fedora Atomic. **The survey (section 5) refuted this:** in Bazzite `var` is a separate subvolume.

### 4.4. Rolling back `var` is not like rolling back `home`
- `home` belongs to one owner, and rolling it back as a whole makes sense. `var` is a shared store for dozens of system programs: rolling it back as a whole would also bring back Flatpak, logs, other containers and btrbk itself.
- Rule for a running system: **individual directories are taken out of `var` snapshots**; it is not rolled back as a whole.
- **Corrected:** I claimed that the rpm database is in `/var`. On rpm-ostree this is wrong: package information is stored in the image and in `/ostree`.

### 4.5. Where the system settings are
- The main settings are in `/etc`, and `/etc` is in the `root` subvolume, not in `var`. So even `home + var` does not give a complete backup.
- `/etc` cannot be captured as a separate snapshot: a snapshot is only made of a whole subvolume.
- `/etc` cannot be made a subvolume either: each ostree deployment has its own copy of `/etc`, and ostree creates a new one at every update.
- Snapshotting `root` as a whole (option B) was rejected: that is tens of GB, growth at every update, and manual repair of the bootloader.
- **Decision:** before each snapshot, save to `home` a tar archive of `/etc`, `ostree admin config-diff` and `rpm-ostree status --json`. They then travel to the external disk together with `home`.

### 4.6. `/etc` metadata
- In `/etc`, owners, permissions, SELinux labels, ACLs, xattrs and symbolic links matter.
- tar preserves SELinux, ACLs and xattrs only with the flags `--selinux --acls --xattrs --xattrs-include='*'`.
- **Refined later (section 4.13):** the mandatory guarantee is `restorecon` after restore. On an ordinary system labels are computed from the policy, and the tar flags are an additional measure.

### 4.7. Why `/etc` is stored in such a non-obvious way
- On atomic systems `/etc` is considered part of the OS version. This is how `rpm-ostree rollback` returns the system together with matching settings.
- ostree does not depend on btrfs and works on any filesystem. Subvolumes are created by the installer, not by ostree.

### 4.8. Can ostree alone be enough
- **Tying an ostree deployment to a btrbk snapshot** is possible, and it is useful after a failed update. But it will not help if the SSD dies, and ostree does not keep a history of `/etc` edits between updates.
- **The difference between `/etc` versions** is not a problem: `/etc` is not unpacked as a whole, only your changes according to `config-diff` are carried over. ostree itself does the same at an update.
- **"Pointing ostree at our snapshot"** is impossible: `/etc` edits do not get into the ostree repository, and the three-way merge takes `/etc` only from the booted deployment.
- **Result:** tar is needed once — to hand the settings over to the new system. After that ostree itself carries them through updates.

### 4.9. Why btrfs snapshots specifically
The wording that was settled on:

> A btrfs snapshot instantly captures the whole of `home` or `var` at one moment, so containers, databases and application settings get into the backup consistent, not "half-written" as with a long tar read from a running system. After the first full copy, only changed blocks go to the external disk, so even large volumes are backed up in minutes and can be snapshotted as often as every hour.

Metadata is an additional advantage (it cannot be forgotten), not the main reason. Reflinks and hardlinks, which Flatpak and podman use heavily, are also preserved.

### 4.10. Excluding Steam
- A btrfs snapshot does not include nested subvolumes: an empty directory remains in their place.
- So game files are moved into separate subvolumes: `steamapps/common` and `steamapps/shadercache`. The `steamapps/compatdata` directory (Proton prefixes with saves) stays in `home`.
- At present `~/.local/share/Steam` is an ordinary directory, and `steamapps` does not exist yet. The subvolumes are easier to create before installing games.
- When `home` is replaced as a whole, the nested subvolumes have to be moved into the new `home`.

### 4.11. Revision: a CLI program is needed
- The goal "restore the system on a fresh installation" requires a long sequence of steps that no ready-made tool automates. btrbk states outright that it has no restore mechanism.
- **Decision:** a thin CLI wrapper in Python. btrbk remains the engine; the program is responsible for installation, status and restore. Python and perl are already in the image.

### 4.12. Study of similar tools (section 6)
Based on a review of the secureblue backup guide and atomic-rollback. **Corrected:** `var` must not be replaced as a whole on a fresh system; it contains state bound to the installation.

### 4.13. Allowlist or denylist for `var`, automatic detection
- An allowlist is too cautious for the goal "as complete as possible". It is better to take everything except a short list of exceptions.
- secureblue's refusal to preserve SELinux labels is a deliberate choice: `restorecon` sets labels according to the current policy, and for a fresh system that is more reliable than old labels.
- **Final decision:** classify the contents of `var` automatically (section 7.6).

---

## 5. System survey

### 5.1. btrfs layout

```
LUKS btrfs (nvme0n1p6, LUKS UUID b9b80d18-…, btrfs UUID fb6940c7-…)
├─ [5]   top level      → /var/mnt/btr_pool
├─ root  (id 256)       → /sysroot, ostree deployments, /etc inside deployments
├─ home  (id 257)       → /var/home
├─ var   (id 258)       → /var   (lib/containers, lib/flatpak — ordinary directories)
└─ _btrbk_snap/  home.20261114T1557, home.20261114T1600

External /dev/sda2 (plain btrfs) → /run/media/pedro/Backup
└─ bazzite_home/  home.20261114T1557
```

`/home` and `/var` are mounted through fstab by `subvol=home` and `subvol=var`. This makes it possible to replace subvolumes without a live USB: the new version takes effect after a reboot.

### 5.2. Problems found

| # | Problem | Consequence | Fix |
|---|---|---|---|
| 1 | The fstab line for `btr_pool` has the **LUKS UUID** (`b9b80d18…`) instead of the **btrfs UUID** (`fb6940c7…`) | the pool is not mounted at boot (`nofail` hides the error) | replace with `UUID=fb6940c7-716a-4e33-8975-a1384c9c7ae1` |
| 2 | No `compress=zstd:1` in the effective mount options | compression does not work | check after fixing item 1 |
| 3 | mbuffer is not installed | `--progress` does not work | install according to step 1 of the guide |
| 4 | The external disk is not encrypted | the backup with `/etc/shadow` and Wi-Fi keys lies in the open | LUKS on the external disk |
| 5 | Snapshot `1600` has not been sent to the external disk | the external copy lags behind | it will be sent at the next `btrbk resume` |
| 6 | Nested subvolumes have not been checked (needs sudo) | they silently drop out of snapshots | `sudo btrfs subvolume list /var/mnt/btr_pool` |
| 7 | It is unknown where AmneziaVPN-service stores its settings | they may be inside the container, not in `home` | search inside `vpn-root` |

### 5.3. Other
- There are 55 directories in `/var/lib`. `rpm-ostree-autovar.conf` has 99 entries, but they describe only the creation of directories and say nothing about the value of the data.
- Machine identifiers for automatic detection: DMI `LENOVO` / `LNVNB161216`, Bluetooth `hci0`.
- coreutils 9.10 supports `mv --exchange` (atomic exchange through `renameat2`).

---

## 6. Analysis of similar tools

| Solution | What it does | What is missing for our goal | What we take |
|---|---|---|---|
| **btrbk** | snapshots, incremental transfer, retention | no restore at all | the engine |
| **snapper + snbk** | snapshots + transfer to an external disk | has to be layered on Bazzite | — |
| **snap-sync, BackSnap** | helpers for send/receive | no system restore | — |
| **Pika / Borg / Déjà Dup** | file backup, works on atomic systems | no consistent snapshots or reflinks | — |
| **btrbk_ext_disk_backup** | btrbk wrapper for an external disk | started manually | the wrapper idea |
| **iohub: udev + systemd** | run when a disk is connected | — | udev rule + `SYSTEMD_WANTS` |
| **atomic-backup** | list of packages and Flatpaks → `reinstall.sh` | no backup of data or `/etc` | fallback path through recipes |
| **secureblue backup guide** | division into layers, tar of `/etc`, selective `/var`, restore order | no btrfs, unpacks `/etc` as a whole, ignores UID, kargs, MOK, crypttab | exclusions, order, prohibitions for `/var` |
| **atomic-rollback** (Rust) | rolls back `root` by replacing the subvolume | only for ordinary Fedora | `RENAME_EXCHANGE`, `syncfs`, checks after steps, report before execution |

**Conclusion of the analysis:** the niche is free. Some solutions make btrfs backups but know nothing about ostree. Others know about ostree but make only file backups. Combining the two is the project's contribution.

---

## 7. Final solution

### 7.1. Protection by layers

| Layer | Where | How we protect it |
|---|---|---|
| OS image | `/ostree` (`root`) | record the version (digest), kargs |
| System settings | `/etc` (`root`) | tar + `config-diff` → into `home` before the snapshot |
| System state | `var` | btrbk, subvolume snapshot |
| User data | `home` | btrbk, subvolume snapshot |
| Games, caches | nested subvolumes | not backed up, can be downloaded again |
| Containers that are easy to recreate | recipes in `home` | `distrobox assemble` ini |

All layers are captured in a single run, so in each backup they are from the same moment.

### 7.2. Preparation (once)
1. Fix fstab (`btr_pool` → btrfs UUID), check compression, install mbuffer.
2. Check nested subvolumes.
3. Create the subvolumes `steamapps/common` and `steamapps/shadercache`. Optionally, a subvolume for `~/.cache`.
4. Encrypt the external disk with LUKS, keep the key file on the encrypted SSD.
5. Mount the external disk by UUID at `/var/mnt/backup` through a mount unit, not in `/run/media/...`.
6. Save the LUKS header and the partition table to a USB stick and keep it as a secret.
7. Save container recipes (`vpn-root.ini`) in `home`, find out where Amnezia stores its settings.

### 7.3. btrbk config

```
transaction_log         /var/log/btrbk.log
lockfile                /var/lock/btrbk.lock
snapshot_preserve_min   2h
snapshot_preserve       24h 7d
target_preserve_min     no
target_preserve         14d 4w 3m

volume /var/mnt/btr_pool
  snapshot_dir _btrbk_snap
  subvolume home
    target /var/mnt/backup/bazzite_home
  subvolume var
    target /var/mnt/backup/bazzite_var
```

### 7.4. Runs

| Unit | When | What it does |
|---|---|---|
| `smartsnap-snapshot.timer` | every hour | `smartsnap capture` → `btrbk snapshot` |
| `smartsnap-send.service` | when the disk is connected (udev `SYSTEMD_WANTS`, `BindsTo=var-mnt-backup.mount`) | `btrbk resume` → notification → optionally unmount |
| `smartsnap-check.timer` | once a day | warn if the external backup is older than 7 days |
| `OnFailure=` | on any error | notification with the error text |
| optional | before `rpm-ostree upgrade` | a snapshot that is kept longer |

`smartsnap capture` writes to `~/.system-backup/`:
- `etc.tar`: `tar --create --preserve-permissions --numeric-owner --selinux --acls --xattrs --xattrs-include='*' -C / etc`
- `etc-diff.txt`: `ostree admin config-diff`
- `rpm-ostree-status.json`: image, digest, layered packages
- `kargs.txt`: `rpm-ostree kargs`
- `machine.json`: DMI (`sys_vendor`, `board_name`, `product_uuid`), Bluetooth MAC addresses, the user's UID/GID
- `flatpak-list.txt`, `layered-packages.txt`: fallback path through recipes (modelled on atomic-backup)

### 7.5. The `smartsnap` program

A single Python file, stored on the external disk next to the snapshots:

```
Backup/
├─ smartsnap/       tool, btrbk, mbuffer, config, unit templates, README
├─ bazzite_home/
└─ bazzite_var/
```

| Command | Purpose |
|---|---|
| `install` | install btrbk and mbuffer, the config, units, mount unit, fstab line |
| `capture` | write system data to `~/.system-backup` (called before a snapshot) |
| `status` | latest local and external snapshot, space, warnings |
| `list` | snapshots with dates and OS versions |
| `restore path <path> [--date]` | take a file or directory out of a snapshot through reflink |
| `restore system [--date] [--dry-run]` | full restore on a fresh system |

Principles taken from atomic-rollback:
- replace subvolumes in a single `mv --exchange` operation, with `syncfs` right after it;
- check after every step; on failure, stop and state where the previous state is;
- if a check cannot be performed, refuse to continue;
- a plan is shown before execution, and execution happens only after confirmation;
- the previous state is never deleted automatically.

### 7.6. Automatic selection of `var` contents

By default everything is taken; exceptions are determined automatically:

1. **Comparison with a fresh installation:**
   - the directory exists only in the backup → **take**;
   - data in the backup, empty on the fresh system → **take**;
   - data in both places → the rules decide.
2. **Is it the same computer:** DMI and Bluetooth MAC addresses from `machine.json` are compared. If they match, `lib/bluetooth` and `lib/boltd` are carried over; otherwise they are skipped.
3. **FHS:** `cache`, `tmp` → skip; `log` → optional.
4. **Rules:**
   - always keep the fresh one: `lib/rpm-ostree`, `lib/rpm-ostree-countme`, `lib/systemd`;
   - ask: `lib/selinux` (only if custom policy modules were installed).

Example of the report before execution:

```
var restore plan  (same machine: yes — DMI and Bluetooth MAC match)
  TAKE   lib/containers       only in backup         12.4 GiB
  TAKE   lib/flatpak          data vs empty           8.1 GiB
  TAKE   lib/bluetooth        same machine            12 KiB
  KEEP   lib/rpm-ostree       rule: install-bound
  KEEP   lib/systemd          rule: install-bound
  SKIP   cache, tmp           FHS: regenerable
  ASK    lib/selinux          custom modules?  [y/N]
```

### 7.7. Restore scenarios

**1. A file, directory or container** (the system is alive): `smartsnap restore path` copies what is needed from `_btrbk_snap/<subvol>.<date>/` through `cp -a --reflink`. No reboot is needed. Rootful containers are stopped first.

**2. A failed update:** `rpm-ostree rollback`. Then the snapshot from the same time is found using `rpm-ostree-status.json`, and individual directories are taken from `var` if necessary.

**3. The SSD died or a new computer** — `smartsnap restore system`:

*Stage 0, manual:* install Bazzite with LUKS and create a user with the same name and UID (usually 1000). Connect and unlock the external disk.

*Stage 1, OS:*
1. Choose the run from which `home` and `var` are taken (it must be the same one).
2. `rpm-ostree rebase` to the recorded image: by digest if it is still in the registry, otherwise by tag.
3. Apply kargs. Reboot.
4. If Secure Boot is enabled: `ujust enroll-secure-boot-key` (nvidia image).

*Stage 2, data (without a live USB):*
1. `btrfs receive` the `home` and `var` snapshots into the pool root.
2. **home:** a writable snapshot `home.restored`, then `mv --exchange home.restored home`, then `syncfs`.
3. **var:** a writable snapshot of the *current* `var` → `var.restored`. Directories from the backup are carried into it according to the plan of section 7.6 (`cp -a --reflink=auto`). Then `mv --exchange var.restored var`, `syncfs`. The running system is not affected.
4. **/etc:** carry over the files from `etc-diff.txt`, except `fstab`, `crypttab`, `machine-id`, `hostname` (on new hardware), `resolv.conf`, `mtab`, `nvme/hostid`, `nvme/hostnqn`, and also `passwd`, `group`, `shadow` (accounts are created anew, not overwritten). Then `restorecon -R /etc`.
5. Create empty nested subvolumes (Steam).
6. Check: every fstab line resolves and its `subvol=` exists; the owner of `home` matches the user's UID. Reboot.

*Stage 3, after the reboot:*
1. `restorecon -R /var`.
2. `smartsnap install`, then the first backup.
3. Check: `systemctl --failed`, `rpm-ostree status`, `flatpak list`, `podman ps -a`, starting `vpn-root`.
4. Download games, recreate containers from recipes if they were not in `var`.
5. After some time, delete the previous `home.restored` and `var.restored` manually.

### 7.8. Order of work
1. The fixes from section 5.2 (fstab, mbuffer, check of nested subvolumes). No risk.
2. Encryption and mount unit of the external disk, udev rule.
3. btrbk config, `smartsnap capture`, units.
4. `install`, `status`, `list`.
5. `restore path`, tested on one file and one directory from `var`.
6. `restore system --dry-run` with the report on `var`.
7. `restore system` in full, tested in a virtual machine with Bazzite.
8. Write down the procedure and test it once in practice.

---

## 8. Risks and open questions

| Question | Status |
|---|---|
| Will `mv --exchange` work for mounted subvolumes, will fstab pick up the new ones at boot | in theory yes (a mount holds on to the subvolume ID), test in a VM |
| Will the btrbk incremental chain continue after a restore, or will the first transfer be full | not established |
| How long old digests of Bazzite images are kept in the registry | not established; the fallback is the tag |
| Is it safe to carry over `lib/selinux` | not carried over by default, we ask |
| Will SELinux labels be preserved when `var.restored` is assembled before the reboot | `restorecon -R /var` is run after the reboot |
| Where AmneziaVPN-service stores its settings | check inside `vpn-root` |
| Which nested subvolumes exist now | needs `sudo btrfs subvolume list` |
| The time between the `var` snapshot and the reboot | changes on the fresh system during that time are lost; the impact is small |

---

## 9. Conclusions

1. **The original guide is reliable as a basis**, but it protects only `home` and depends on whether the scheduled run coincides with the disk being connected. On a system with rootful containers and edits on the host this is not enough: a considerable part of the state is in `var` and `/etc`.
2. **The Bazzite layout suits the task:** `home` and `var` are separate subvolumes and are mounted by name from fstab. This makes it possible to snapshot them consistently and replace them without a live USB.
3. **btrfs snapshots were chosen for consistency and incrementality**, not only for preserving metadata. `/etc` cannot be a subvolume because of how ostree is built, so it is saved as an archive inside `home`. This is not a way around ostree but a way to hand the settings over to it once on the new system.
4. **A ready-made solution does not exist.** btrbk and snbk know nothing about ostree, and secureblue and atomic-backup do not use btrfs. A program of our own is justified only for restore; creating backups stays with btrbk.
5. **The main lessons from similar tools:** replace a subvolume in one atomic operation, check every step and do not continue blindly, do not carry over `var` state bound to the installation, always run `restorecon`.
6. **Automatic classification of `var`** (comparison with a fresh installation, machine identifiers, FHS and 3–4 rules) gives completeness without maintaining lists by hand, and the original snapshot always remains in case of an error.
7. **The first step is to fix the problems found** (UUID in fstab, mbuffer, disk encryption), then make the run on connection. Full restore must be tested in a VM before it is relied on.

---

## Sources

- btrbk: https://man.archlinux.org/man/btrbk.1.en
- Restoring with btrbk (Calculate Linux): https://wiki.calculate-linux.org/btrbk
- snbk: https://man.archlinux.org/man/snbk.8.en
- snbk on Fedora: https://discussion.fedoraproject.org/t/how-i-use-snbk-for-automated-snapper-backups-with-btrfs-send-receive/198841
- BackSnap: https://github.com/andreaskielkopf/BackSnap
- btrbk_ext_disk_backup: https://github.com/crigertg/btrbk_ext_disk_backup
- Offline backup with udev and systemd: https://blog.iohub.dev/building-a-reliable-offline-backup-system-with-udev-and-systemd/
- atomic-backup: https://codeberg.org/solidc0re/atomic-backup
- secureblue backup guide: https://x144k.github.io/secureblue-backup
- atomic-rollback: https://github.com/rocketman-code/atomic-rollback (redirects to PlasticRocket/atomic-rollback)
- Silverblue backup (discussion): https://discussion.fedoraproject.org/t/recommendation-for-backup-snapshotting-on-silverblue/87418
- Full Bazzite backup (uBlue forum): https://universal-blue.discourse.group/t/how-can-i-make-a-full-backup-nvm-just-delete/2289
