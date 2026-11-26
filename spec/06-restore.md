## 6. Restoring a path

`smartsnap list [--backup-root DIR]` prints snapshots with date, subvolume, image version from the bundle, kind (mirror, or savepoint with its label, 5.9), and location (local or target). Details and decisions of M3 (where snapshots are looked for, the date forms, what is renamed and how): E.17.

`smartsnap restore path <path> [--date D] [--from local|target] [--to DIR] [--backup-root DIR]`:

- Resolves `<path>` to its subvolume and the nearest snapshot at or before `--date` (default: newest).
- Copies with `cp -a --reflink=auto`. Without `--to`, the destination is the original location; an existing destination is first renamed to `<name>.before-restore.<timestamp>`, never overwritten.
- For paths under `/var/lib/containers`, refuses while rootful containers are running.
- Runs `restorecon -R` on the destination when SELinux is enabled.
- With `--backup-root`, works on any Linux against a manually opened disk and performs no Bazzite checks.

---

## 7. Restoring a system

### 7.1 Starting point (manual)

1. Install Bazzite of the same image flavour, with LUKS, creating a user with the same name.
2. Boot it and open the backup disk with the passphrase: in the file manager (KDE opens a LUKS disk on a click and
   mounts it under `/run/media/<user>/`) or by hand.
3. Run `<mount>/smartsnap/smartsnap restore system --backup-root <mount>` once; or, with the disk closed,
   `--device <partition>`, and the tool opens and mounts the disk itself. With `--reboot` the person then only
   types the passphrase and answers the plans: the reboots and the runs after them follow by themselves (7.2).

### 7.2 Properties of the procedure

- **Resumable.** Progress is stored in `<pool>/.smartsnap-restore/state.json`, never under `/var`: B7 exchanges `var`, and anything written to `var` after its snapshot would stay in the old version and show stale progress after the reboot. Before an exchange the state records the ids of both subvolumes; after a crash the next run decides whether the exchange happened by looking at which id the name now has, not by trusting a marker, then writes the marker. Rerunning the same command continues after a reboot. **The restore continues by itself** (decided 2026-11-23, user): where a phase needs a reboot (A6, B9) the tool asks whether to reboot now (`[y/N]`; `--reboot` answers yes in advance) and reboots on yes; after the next login a terminal opens with the same command, which opens the disk again (`--device`, passphrase) and goes on. The details are in E.21; nothing of it answers a plan for the person. The restore needs the pool mounted. A fresh installation has no fstab line for the pool top level (E.19), so when the pool is not mounted, the first plan of the run includes mounting it at the configured path (the device is that of `/sysroot`; `/` is composefs, E.21) and adding its fstab line, by the btrfs UUID (appendix A, finding 1), with the options of the existing lines; confirmed with that plan like any other change (Q22, user, 2026-11-21). This also makes the checks of 2.3 pass for step C4. A pool line that exists but names another device stops the run.
- **Plan first.** Each phase prints what it will do and waits for confirmation; the steps with a list of choices (B6, B7) ask with the template of section 8. `--dry-run` prints all phases and changes nothing.
- **Verify each step.** A step whose result cannot be verified stops the run, stating what was done and where the previous state is.
- **Nothing deleted.** Replaced subvolumes remain as `home.before-restore.<ts>` and `var.before-restore.<ts>`.

### 7.3 Phase A: operating system

| Step | Action | Verify |
|---|---|---|
| A1 | Choose a backup run; the same timestamp is used for `home` and `var` | both snapshots and a readable bundle exist |
| A2 | Compare the image name in `image.json` with the booted one | names equal, else stop (non-goal) |
| A3 | If the version differs and the user wants the old one: `rpm-ostree rebase` to the recorded tag; digest only on request | staged deployment shows the reference and the recorded digest (E.21) |
| A4 | Layer the recorded packages, if any | staged deployment lists them |
| A5 | Add kernel arguments present in `kargs.txt` and absent now, after showing the difference | `rpm-ostree kargs` |
| A6 | Reboot if A3–A5 changed anything | booted deployment matches |

Secure Boot key enrollment (`ujust enroll-secure-boot-key`) is printed as a manual reminder on nvidia images.

### 7.4 Phase B: data

| Step | Action | Verify |
|---|---|---|
| B1 | `btrfs send <target>/bazzite_home/home.<ts> \| btrfs receive <pool>/_btrbk_snap/` | received subvolume has a received UUID |
| B2 | `btrfs subvolume snapshot` of it to `<pool>/home.restored` | writable subvolume exists |
| B3 | Check the user's home inside it is owned by the current UID; if not, stop and explain | `stat` |
| B4 | Recreate excluded nested subvolumes from `subvolumes.json` inside `home.restored`, empty, with flags and ownership; place `NOT-BACKED-UP.txt` in each (5.7) | `btrfs subvolume show` |
| B5 | Exchange `home.restored` and `home` (`mv -T --exchange`), `syncfs`; rename the old one to `home.before-restore.<ts>` | names resolve to the expected subvolume ids |
| B6 | `/etc`: section 7.6 | listed files present, `restorecon` clean |
| B7 | `var`: section 7.5; skipped entirely when nothing is taken | as listed there |
| B8 | Check every fstab line resolves and each `subvol=` exists | — |
| B9 | Reboot | — |

If `mv -T --exchange` is unavailable or T-swap fails, B5 falls back to two plain renames with a `syncfs` between them; the window in which `home` does not exist is harmless on a running system and is closed before reboot.

### 7.5 Directories taken from `var`

By default every offered directory is taken where possible (decided 2026-11-22, user: bringing the system back is what the tool is for), and the choice is made with the template of section 8. Possible means: the directory exists in the backup, the condition of the row below holds, and the SSD has room for all of them, checked in the plan before anything is copied (the copy comes from another disk, so `--reflink` cannot share extents and the whole size is written). `--var-keep DIR` leaves an offered one out; `--var-take DIR` adds a path that is not offered:

| Directory | Offered when |
|---|---|
| `lib/flatpak` | always, as an alternative to installing from the list (replaces the directory; followed by `flatpak update`) |
| `lib/containers` | always; replaces the directory |
| `lib/bluetooth`, `lib/fprint`, `lib/boltd` | DMI and Bluetooth address in `machine.json` match this machine |
| `usrlocal` | always (it brings back the old `/usr/local/bin/smartsnap` and its units in `lib/systemd/system`, which nothing enables: their links and the udev rule are in `/etc`, never transferred, 7.6; step C4 replaces them) |

Never taken, with or without request: `lib/rpm-ostree`, `lib/rpm-ostree-countme`, `lib/systemd`, the symlinks `lib/rpm` and `lib/selinux`, `cache`, `tmp`, `home`.

**Only in the backup** (2026-11-26): a directory of the backup's `var` or `var/lib` that the table does not offer, that is not never taken, and that the fresh `var` does not have is named in one line of the plan (`only in the backup, not offered: …`), without its size; `--var-take DIR` takes it. The fresh system is the reference (E.10, what the target can tell), so the line holds what the person added (a service, a program's state), not what the image creates; whether such a directory is worth taking cannot be seen, so none is offered.

Method: snapshot the current `var` to `<pool>/var.restored`; copy each selected directory from `<target>/bazzite_var/var.<ts>/` into it with `cp -a --reflink=auto`, replacing the directory there; exchange `var.restored` and `var` as in B5. The running system is not modified, and the `var` snapshot is read straight from the backup disk without `btrfs receive`.

Ownership: compare the captured `passwd`/`group` with the current system. For every numeric id that maps to a different name, list the affected files in the selected directories and remap them by name; ids with no counterpart stop the run.

Consequence: `var` has no common parent with the target afterwards, so the first backup of `var` after a restore is a full transfer.

### 7.6 Transferring `/etc`

Decided 2026-11-15 (Q13, option c). Unlike `var` (D3), `/etc` has a reference to compare with: a freshly installed system has its own `ostree admin config-diff`, and the question is only which of the old entries are the user's decisions and which the system created itself. The recorded diff (E.7) has 79 such files besides a dozen decisions; asking a person to confirm 79 lines does not work, so the tool decides by comparison and shows only the differences.

**Inputs.** `etc-diff.txt` and `etc.tar` from the bundle (the old system); `ostree admin config-diff` and the live files of `/etc` (the fresh system).

**Never transferred** (groups that are wrong on any new system, no question asked):

| Group | Paths |
|---|---|
| Accounts | `passwd`, `group`, `shadow`, `gshadow`, `subuid`, `subgid`, their `-` backup copies, `.pwd.lock` |
| Install- or machine-bound | `fstab`, `crypttab`, `machine-id`, `hostname` (same machine only), `resolv.conf`, `mtab`, `adjtime`, `nvme/hostid`, `nvme/hostnqn`, `sysconfig/anaconda`, `.updated`, `.rpm-ostree-shadow-mode-fixed*.stamp`, `.fedora-kinoite-*`, anything under `smartsnap/keys` |
| Image bookkeeping | `bazzite/**` (restoring `image_name` or `fedora_version` would misreport the installed image) |
| Policy store | `selinux/targeted/**` |
| Runtime state tied to numeric ids | `systemd/system.control/**` |
| smartsnap's own generated files | `smartsnap/*.conf` (`btrbk.conf`, and those of the archive model), the units `systemd/system/smartsnap-*` and their links in `*.wants/`, `udev/rules.d/90-smartsnap.rules`, and `xdg/autostart/smartsnap-restore.desktop` while a restore runs (E.21): generated by `install` (4.1, E.8) and written again by step C4, together with the binary they start and the new key; taken early they start `send` at the reboot B9 without either (found by the VM test, 2026-11-21). `smartsnap/config.toml` is the person's and is decided like any other file |

**For every other entry marked `A` or `M` in the old diff**, the default is chosen by comparing with the fresh system:

| In the fresh diff | Content on the fresh system | Default |
|---|---|---|
| absent | absent or equal to the image default | **take**: the system does not create such a file by itself, so the user did |
| present | identical to the old file (content and mode) | skip: nothing to transfer |
| present | different | **keep the new file** and list it in the plan; exception: known user settings (`locale.conf`, `vconsole.conf`, `X11/xorg.conf.d/00-keyboard.conf`), where the default is take. Network profiles are deliberately not in this list: a profile that exists on both systems differs in its internal id, so the new one is kept, while a profile that exists only on the old system is taken by the first row. `localtime` is also not in the list: the fresh installation sets its own, and the plan shows the difference |

The plan lists "take" entries, differing entries (with both default and reason) and the never-transferred groups as counts only. **Every file can be switched individually**, not only a group, with the template of section 8; only the items with a choice (take or keep) are numbered: identical files and the never-transferred groups are not.

**What the plan shows for a file that differs on both systems** (the case where the default is "keep the new one"):

- the keys that differ, for the formats that have keys (`.nmconnection`, systemd units, other INI-style files), as `section.key: old → new`; for other files, the number of differing lines;
- values of secrets are hidden (`<hidden>`): keys whose name contains `psk`, `password`, `secret`, `token`, `key` or `pass`;
- in a NetworkManager profile `connection.uuid` and `connection.timestamp` differ on every installation and every connection; they are ignored when deciding "equal or different" and are not listed. **[test T-etc]**

This case is real on the development machine: the DNS server `8.8.4.4` that AmneziaVPN needs is stored by `nmcli` in the connection profile. If the same Wi-Fi network is connected during the installation, the profile exists on both systems and the rule keeps the new one, without the DNS setting. The rule stays as it is; the plan makes the loss visible (`ipv4.dns: 8.8.4.4 → (not set)`) and one switch takes the old file.

**Newer image.** When the image version in `image.json` differs from the booted one, every entry marked `M` whose path exists under `/usr/etc` of the running image is flagged "overrides the image default" in the plan, because an old modified file replaces a default that may have changed. This is what ostree itself does at an update, so the behaviour is consistent; the flag only makes it visible. With equal versions there is no flag. A file the user takes over an existing one is first copied beside itself as `<name>.before-restore.<ts>`.

**Directories.** A directory entry and the entries below it form one item of the plan. The decision is made per file; the directory itself is created when needed with the mode and owner recorded in `etc.tar`, and is never extracted recursively on its own. Entries marked `D` are listed and not acted on.

**The fresh reference is taken once.** Before the first write to `/etc`, and after the reboot of Phase A (so it reflects the image the data will run on), the tool saves to `<pool>/.smartsnap-restore/fresh-etc/`:

- `config-diff.txt`: the fresh `ostree admin config-diff`;
- `files.tar`: every file of `/etc` whose path is in the old diff and exists on the fresh system, taken with the flags of `etc.tar` (a few small files, so the copies are kept, not only checksums);
- `sums.json`: sha256, mode and owner of each of them.

A list of paths is not enough, because the comparison "equal or different" needs the content, and after a partial write the live files no longer show the original. With the copies, a resumed run builds the same plan, the plan can be shown again, and a single replacement can be undone. The directory is not under `var`, see 7.2. It is kept after the restore (small) and is never deleted by the tool.

**Measured on the base VM image [T-etc-fresh, Q14], 2026-11-21:** the fresh diff contains every generated file of the recorded diff, so no pattern moves into the never-transferred groups. Of the 34 recorded `M`/`A` entries outside those groups, 27 are in the fresh diff (all the generated groups of E.7 and the installer choices `locale.conf`, `vconsole.conf`, `localtime`, `X11/xorg.conf.d/00-keyboard.conf`) and are decided by the content comparison above; the 7 that are absent are all user decisions (the two NetworkManager profiles and the old btrbk files), which the first row takes. The `D` entry is in both. Details in E.20.

Followed by `restorecon -R /etc` when SELinux is enabled (`context.selinux_enabled`).

### 7.7 Phase C: after the reboot

| Step | Action |
|---|---|
| C1 | `restorecon -R` on directories taken into `/var`, when SELinux is enabled |
| C2 | Install system Flatpaks from `flatpak-system.txt` that are missing, unless `lib/flatpak` was taken; asked with the template of section 8, each installed by default (`--flatpak-skip APP`). The applications only: the system overrides (`/var/lib/flatpak/overrides`, inside `lib/flatpak`) are not brought back, not covered by decision (Q24); the user's overrides come back with `home` |
| C3 | Deferred (decided 2026-11-22, user): recipes are not recorded yet (5.4), and the containers come back with `home` (the user's) and with `lib/containers` (B7, taken by default) |
| C4 | Printed, not run (the restore runs from the disk, which `disk adopt` needs closed): `<disk>/smartsnap/smartsnap install --enable-timers`, close the disk, `smartsnap disk adopt <device>` (5.2), `smartsnap send` |
| C5 | Report: `systemctl --failed`, `rpm-ostree status`, `flatpak list`, `podman ps -a`, and whether the first `home` transfer was incremental |

---

