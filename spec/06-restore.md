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
| B6 | The identity of the computer (below), then `/etc`: section 7.6 | listed files present, `restorecon` clean |
| B7 | `var`: section 7.5; skipped entirely when nothing is taken | as listed there |
| B8 | Check every fstab line resolves and each `subvol=` exists | — |
| B9 | Reboot | — |

**The identity of the computer** (ADR-0061), asked once before B6 as one item of the template of section 8:
keep the identity of the backed-up computer (`backup`) or give this one its own (`new`). It decides every rule with
`unless: same machine` of the list of differences (E.23): `machine-id`, `hostname` and the ssh host keys in B6, the
secret of NetworkManager, the drift of the clock and the directories of the same machine in B7. Its default is
`restore_var.same_machine`: `backup` when the DMI fields both systems know are equal and every Bluetooth adapter of
the backup is here (7.5), shown with the fields that decided it; `new` otherwise. `backup` is right for the same
computer, or when the backed-up one is gone for good; `new` when that computer is still in use, since two running
computers with one identity confuse ssh clients and the network. `--identity backup|new` answers it in advance.

If `mv -T --exchange` is unavailable or T-swap fails, B5 falls back to two plain renames with a `syncfs` between them; the window in which `home` does not exist is harmless on a running system and is closed before reboot.

### 7.5 Directories taken from `var`

By default every offered directory is taken where possible (decided 2026-11-22, user: bringing the system back is what the tool is for), and the choice is made with the template of section 8. Possible means: the directory exists in the backup, the condition of the row below holds, and the SSD has room for all of them, checked in the plan before anything is copied (the copy comes from another disk, so `--reflink` cannot share extents and the whole size is written). `--var-keep DIR` leaves an offered one out; `--var-take DIR` adds a path that is not offered:

| Directory | Offered when |
|---|---|
| `lib/flatpak` | always, as an alternative to installing from the list (replaces the directory; the applications are updated later by the system, so the restore needs no network for them) |
| `lib/containers` | always; replaces the directory |
| `lib/bluetooth`, `lib/fprint`, `lib/boltd` | the identity of the backup is kept (7.4; by default when DMI and Bluetooth address in `machine.json` match this machine) |
| `usrlocal` | always (it brings back the old `/usr/local/bin/smartsnap` and its units in `lib/systemd/system`, which nothing enables: their links and the udev rule are in `/etc`, never transferred, 7.6; step C4 replaces them) |

Never taken, with or without request: a directory that a rule of `var` of the list of differences holds (E.23), one below it, or one that holds it.

**Only in the backup** (2026-11-26): a directory of the backup's `var` or `var/lib` that the table does not offer, that is not never taken, and that the fresh `var` does not have is named in one line of the plan (`only in the backup, not offered: …`), without its size; `--var-take DIR` takes it. The fresh system is the reference (E.10, what the target can tell), so the line holds what the person added (a service, a program's state), not what the image creates; whether such a directory is worth taking cannot be seen, so none is offered.

Method: snapshot the current `var` to `<pool>/var.restored`; copy each selected directory from `<target>/bazzite_var/var.<ts>/` into it with `cp -a --reflink=auto`, replacing the directory there; exchange `var.restored` and `var` as in B5. The running system is not modified, and the `var` snapshot is read straight from the backup disk without `btrfs receive`.

Ownership: compare the captured `passwd`/`group` with the current system. For every numeric id that maps to a different name, list the affected files in the selected directories and remap them by name; ids with no counterpart stop the run.

Consequence: `var` has no common parent with the target afterwards, so the first backup of `var` after a restore is a full transfer.

### 7.6 Transferring `/etc`

Decided 2026-11-15 (Q13), changed by model A of the restore (ADR-0042, ADR-0062, 2026-11-28): the old system's
`ostree admin config-diff` names what was changed in `/etc` against the image; every such entry is taken, except
what a rule of the list of differences holds (E.23). An entry not in the diff is a default of the image, which the
new image brings in its own version, as an update of ostree does.

**Inputs.** `etc-diff.txt` and `etc.tar` from the bundle (the old system); the live files of `/etc` (the fresh
system), taken once as the fresh reference below.

**Not transferred** (no question asked): an entry that a rule of `etc` of the list of differences holds (E.23,
`differences.etc_rule`); the plan names its rule. A rule with `unless: same machine` (the identity of the computer)
holds unless the identity of the backup is kept (7.4, ADR-0061).

**Every other entry marked `A` or `M` in the old diff** is taken; one equal to the file of the fresh system
(content, mode and owner) is skipped, since there is nothing to transfer. The plan lists the taken entries, with what
differs from the fresh file where there is one, and the rules as counts only. **Every taken file can be switched to
keep this system's version**, with the template of section 8; the skipped files and the rules are not numbered.

**What the plan shows for a file that differs on both systems:**

- the keys that differ, for the formats that have keys (`.nmconnection`, systemd units, other INI-style files), as `section.key: old → new`; for other files, the number of differing lines;
- values of secrets are hidden (`<hidden>`): keys whose name contains `psk`, `password`, `secret`, `token`, `key` or `pass`;
- in a NetworkManager profile `connection.uuid` and `connection.timestamp` differ on every installation and every connection; they are ignored when deciding "equal or different" and are not listed. **[test T-etc]**

This case is real on the development machine: the DNS server `8.8.4.4` that AmneziaVPN needs is stored by `nmcli`
in the connection profile. If the same Wi-Fi network is connected during the installation, the profile exists on both
systems; the backup's is taken, with the DNS setting, and the plan shows what the fresh one had
(`ipv4.dns: 8.8.4.4 → (not set)`).

**Newer image.** When the image version in `image.json` differs from the booted one, every entry marked `M` whose path exists under `/usr/etc` of the running image is flagged "overrides the image default" in the plan, because an old modified file replaces a default that may have changed. This is what ostree itself does at an update, so the behaviour is consistent; the flag only makes it visible. With equal versions there is no flag. A file the user takes over an existing one is first copied beside itself as `<name>.before-restore.<ts>`.

**Directories.** A directory entry and the entries below it form one item of the plan. The decision is made per file; the directory itself is created when needed with the mode and owner recorded in `etc.tar`, and is never extracted recursively on its own. Entries marked `D` are listed and not acted on.

**The fresh reference is taken once.** Before the first write to `/etc`, and after the reboot of Phase A (so it reflects the image the data will run on), the tool saves to `<pool>/.smartsnap-restore/fresh-etc/`:

- `config-diff.txt`: the fresh `ostree admin config-diff`;
- `files.tar`: every file of `/etc` whose path is in the old diff and exists on the fresh system, taken with the flags of `etc.tar` (a few small files, so the copies are kept, not only checksums);
- `sums.json`: sha256, mode and owner of each of them.

A list of paths is not enough, because the comparison "equal or different" needs the content, and after a partial write the live files no longer show the original. With the copies, a resumed run builds the same plan, the plan can be shown again, and a single replacement can be undone. The directory is not under `var`, see 7.2. It is kept after the restore (small) and is never deleted by the tool.

**Measured on the base VM image [T-etc-fresh, Q14], 2026-11-21**, under the comparison of before 2026-11-28: of
the 34 recorded `M`/`A` entries outside the rules, 27 are in the fresh diff and 7 are not (the two NetworkManager
profiles and the old btrbk files). Which of the entries the fresh system writes differ between installations and
images, and so must be rules, was observed in step 2 of M13 (E.20): the rules `compiled from the image` and `the
subscriptions of the print server` come from it; `localtime`, the only other one, is the person's choice and is
taken. Details in E.20.

**The accounts** (ADR-0042, ADR-0063; module `restore_accounts`, step `B6.accounts`, before the files): the users
and groups of the backup are merged into those of this system by name, not copied, so that the image's own accounts
keep the numbers this system gave them. A user or group this system lacks (in `/etc` and in `/usr/lib`) is added
with its old number, the primary group by its name; a group the backup has in `/etc/group` and this system only in
`/usr/lib/group` (an image group the person joined) moves to `/etc/group` with this system's number; the members of a
group are those of both systems. The backup's line of `shadow` is taken for every user but root, so the person's
password is the old one; the plan names it ("the password typed at the installation stops working"). The ranges of
`subuid` and `subgid` of a user of the backup are the backup's (the rootless containers in `home` are owned by them).
A number taken here by another name, or a range that overlaps one of another user, stops the run before anything is
written. Each changed file is kept beside itself as `<name>.before-restore.<time>`.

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

