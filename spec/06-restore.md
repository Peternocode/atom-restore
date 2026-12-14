## 6. Restoring a path

`atom-restore list [--backup-root DIR]` prints snapshots with date, subvolume, image version from the bundle, kind (mirror, or savepoint with its label, 5.9), and location (local or target). Details and decisions of M3 (where snapshots are looked for, the date forms, what is renamed and how): E.17.

`atom-restore restore path <path> [--date D] [--from local|target] [--to DIR] [--backup-root DIR]`:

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
3. Run `<mount>/atom-restore/atom-restore restore system --backup-root <mount>` once; or, with the disk closed,
   `--device <partition>`, and the tool opens and mounts the disk itself. With `--reboot` the person then only
   types the passphrase and answers the plans: the reboots and the runs after them follow by themselves (7.2).

### 7.2 Properties of the procedure

- **Resumable.** Progress is stored in `<pool>/.atom-restore-restore/state.json`, never under `/var`: B7 exchanges `var`, and anything written to `var` after its snapshot would stay in the old version and show stale progress after the reboot. Before an exchange the state records the ids of both subvolumes; after a crash the next run decides whether the exchange happened by looking at which id the name now has, not by trusting a marker, then writes the marker. Rerunning the same command continues after a reboot. **The restore continues by itself** (decided 2026-11-23, user): where a phase needs a reboot (A6, B9) the tool asks whether to reboot now (`[y/n]`; `--reboot` answers yes in advance) and reboots on yes; after the next login a terminal opens with the same command, which opens the disk again (`--device`, passphrase) and goes on. The details are in E.21; nothing of it answers a plan for the person. The restore needs the pool mounted. A fresh installation has no fstab line for the pool top level (E.19), so when the pool is not mounted, the first plan of the run includes mounting it at the configured path (the device is that of `/sysroot`; `/` is composefs, E.21) and adding its fstab line, by the btrfs UUID (appendix A, finding 1), with the options of the existing lines; confirmed with that plan like any other change (Q22, user, 2026-11-21). This also makes the checks of 2.3 pass for step C4. A pool line that exists but names another device stops the run.
- **The way back first** (module `wayback`, ADR-0106, ADR-0108). Step A0, before the first write of the system and after A2: a pinned copy of the booted deployment, and the lines that take the system back, said again before each restart the restore asks for: hold the boot menu with the Up arrow (it waits one second), take the entry of the copy by its number `(ostree:N)`, make it the default there (`ostree admin set-default N`), `mv -T --exchange` of `home` and `var`, restart. Step C6, after phase C: which deployment booted and which was expected, three checks (graphical login, no new failed unit, the home of the user), what is not checked, the lines of return; the same in `outcome.json`. Nothing is undone automatically.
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
| B4 | Recreate excluded nested subvolumes from `subvolumes.json` inside `home.restored`, empty, with flags and ownership; place `NOT-BACKED-UP.txt` in each (5.7); beside an excluded `steamapps/common` drop the `appmanifest_*.acf` files of the copy (ADR-0136) | `btrfs subvolume show` |
| B5 | Exchange `home.restored` and `home` (`mv -T --exchange`), `syncfs`; rename the old one to `home.before-restore.<ts>` | names resolve to the expected subvolume ids |
| B6 | The identity of the computer (below), then `/etc`: section 7.6 | listed files present, `restorecon` clean |
| B7 | `var`: section 7.5 | as listed there |
| B8 | Check every fstab line resolves and each `subvol=` exists | — |
| B9 | Reboot | — |

**The identity of the computer** (ADR-0061, ADR-0132), asked once at the start as `restore or copy? [r/c]`, with the hardware as a hint and no default (before it was one item of the template of section 8, before B6):
keep the identity of the backed-up computer (`backup`) or give this one its own (`new`). It decides every rule with
`unless: same machine` of the list of differences (E.23): `machine-id`, `hostname` and the ssh host keys in B6, the
secret of NetworkManager, the drift of the clock and the directories of the same machine in B7. Its default is
`restore_var.same_machine`: `backup` when the DMI fields both systems know are equal and every Bluetooth adapter of
the backup is here (7.5), shown with the fields that decided it; `new` otherwise. `backup` is right for the same
computer, or when the backed-up one is gone for good (it moved here); `new` when that computer is still in use (this
is a copy) or the person is not sure, since two running computers with one identity confuse ssh clients and the
network and a new identity costs only the pairings and the trust of ssh clients (ADR-0072). `--identity backup|new`
answers it in advance; without a terminal nothing is asked, the run stops and names the flag (section 8).

If `mv -T --exchange` is unavailable or T-swap fails, B5 falls back to two plain renames with a `syncfs` between them; the window in which `home` does not exist is harmless on a running system and is closed before reboot.

### 7.5 `var` from the backup

Decided 2026-11-22 (user: bringing the system back is what the tool is for), changed by model A of the restore
(ADR-0042, ADR-0063, 2026-11-28): `var` is the backup's, whole, except the rows of the list of differences (E.23),
where this system's version is kept; what an update of ostree does with `var` (3.2). The rules of `var` with
`unless: same machine` (the Bluetooth pairings, fingerprints and Thunderbolt devices, the secret of NetworkManager,
the drift of the clock) hold unless the identity of the backup is kept (7.4). `--var-keep PATH` keeps this system's
version of one more path; a path a rule already keeps, or one neither `var` has, is refused (exit 3). B7 has no list
of choices: its plan names the rows by rule, the paths kept by `--var-keep`, the accounts whose numbers differ, and
the room, and is confirmed with the question of the phase (section 8).

Method: `btrfs send <target>/bazzite_var/var.<ts> | btrfs receive <pool>/<snapshot_dir>/` (as B1 for `home`); a
writable snapshot of it as `<pool>/var.restored`; each row and kept path there replaced by this system's, copied from
the live `var` with `cp -a --reflink=auto` (the same file system, so the copy shares extents); then `var.restored`
and `var` exchanged as in B5. The running system is not modified. Room: the pool must have free the size of the
backup's `var`, checked in the plan before anything is received. The first run also checks the sum of `home` and `var`
against the free space of the pool (the reserve of ADR-0129 kept; an unfinished receive of an earlier run counts as free)
before the copy of A0 and before the first question after the scenario (ADR-0132): a restore that cannot finish
changes nothing, and the sum is recorded as `space` in `state.json`.

Ownership: compare the captured `passwd`/`group` with the current system (after the accounts of B6, 7.6). For every
numeric id that maps to a different name here, the entries of `var.restored` outside the rows are remapped by name.
An id of an account this system does not have (an account of the old image that the new one lacks) keeps its number,
and the plan names it.

Consequence: `var` keeps the received snapshot as its parent, so the first backup of `var` after a restore is
incremental, as that of `home` is.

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

**Every other entry marked `A` or `M` in the old diff** is decided by the two `config-diff` (ADR-0065):

| In the fresh diff | Content on the fresh system | Default |
|---|---|---|
| absent | absent or another (the image's default) | **take**: the system does not write such a file by itself, so the person did |
| present | equal to the old file (content, mode and owner) | skip: nothing to transfer |
| present | different | **keep the fresh one**: the rule `written by both systems` of E.23; the plan lists it with what differs |

When the identity of the backup is kept (7.4), `machine-id`, `hostname` and the ssh host keys are taken although both
systems wrote them. The choices of the installer (`locale.conf`, `vconsole.conf`, `localtime`, the keyboard) are in
both diffs, so the fresh ones stay: the person made them in the installer of this system. A mistake of the rule
leaves the restored file different from the backup, where the report of step 4 and T-diff see it, and the old file is
in the backup. The plan lists the taken and the kept entries, with what differs, and the other rules as counts only.
**Every taken or kept file can be switched**, with the template of section 8; the skipped files and the rules are not
numbered.

**What the plan shows for a file that differs on both systems** (kept by default):

- the keys that differ, for the formats that have keys (`.nmconnection`, systemd units, other INI-style files), as `section.key: old → new`; for other files, the number of differing lines;
- values of secrets are hidden (`<hidden>`): keys whose name contains `psk`, `password`, `secret`, `token`, `key` or `pass`. **[test T-etc]**

This case is real on the development machine: the DNS server `8.8.4.4` that AmneziaVPN needs is stored by `nmcli`
in the connection profile. If the same Wi-Fi network is connected during the installation, the profile exists on both
systems and the rule keeps the new one, without the DNS setting. The plan makes the loss visible
(`ipv4.dns: 8.8.4.4 → (not set)`) and one switch takes the old file.

**Newer image.** An entry marked `M` whose default in the running image (`/usr/etc/<path>`) differs from the one
the old file was changed from (`usr-etc-sums.json`, recorded by `send`) is flagged "overrides the default of the
newer image": the person's file replaces a default that changed. This is what ostree itself does at an update, so the
behaviour is consistent; the flag only makes it visible. A file the user takes over an existing one is first copied beside itself as `<name>.before-restore.<ts>`.

**Directories.** A directory entry and the entries below it form one item of the plan. The decision is made per file; the directory itself is created when needed with the mode and owner recorded in `etc.tar`, and is never extracted recursively on its own. Entries marked `D` (the person deleted a file of the image on the old system) are kept by default and shown as
items of the template, `keep`; switched to `delete`, the file moves beside itself as `<name>.before-restore.<time>`
(ADR-0062: a deletion of a default lasts reboots and updates, and deleting `nsswitch.conf` stops the system from
starting, E.20, so the plan says to delete only what one knows). A `D` entry that this system does not have either,
or that a rule holds, is listed only.

**The fresh reference is taken once.** Before the first write to `/etc`, and after the reboot of Phase A (so it reflects the image the data will run on), the tool saves to `<pool>/.atom-restore-restore/fresh-etc/`:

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

**The local changes of SELinux** (module `restore_selinux`, step `B6.selinux`, after the accounts): the policy store
is not transferred (E.23), and the person's booleans, file contexts and ports live in it; `selinux-local.txt` holds
them as `semanage export` printed them at capture. The lines this system does not have are given to `semanage import`;
the `-D` lines of the export, which would first delete every local change of a kind, are left out, because the fresh
system has local changes of its own (on the base VM image: three booleans and `permissive bootupd_t`) and they stay.
Nothing is done without SELinux or without the file. Policy modules of the person's own (`semodule -i`) are not in
the export and are not restored.

Followed by `restorecon -R /etc` when SELinux is enabled (`context.selinux_enabled`).

### 7.7 Phase C: after the reboot

| Step | Action |
|---|---|
| C1 | `restorecon -R -x /var` (the backup's `var`, without the subvolumes mounted below it), when SELinux is enabled |
| C2 | Install system Flatpaks from `flatpak-system.txt` that are missing, unless B7 brought the backup's `lib/flatpak` (it does unless `--var-keep lib/flatpak`); asked with the template of section 8, each installed by default (`--flatpak-skip APP`). The system overrides (`/var/lib/flatpak/overrides`) come with the backup's `lib/flatpak` (7.5); with `--var-keep lib/flatpak` only the applications are installed and the system overrides are not brought back, not covered by decision (Q24); the user's overrides come back with `home` |
| C3 | Deferred (decided 2026-11-22, user): recipes are not recorded yet (5.4), and the containers come back with `home` (the user's) and with `lib/containers` (in the backup's `var`, B7) |
| C4 | Printed, not run (the restore runs from the disk, which `disk adopt` needs closed): `<disk>/atom-restore/atom-restore install --enable-timers`, close the disk, `atom-restore disk adopt <device>` (5.2), `atom-restore send` |
| C5 | Report: `systemctl --failed`, `rpm-ostree status`, `flatpak list`, `podman ps -a`, and whether the first `home` transfer was incremental |

### 7.8 The whole difference

The restore shows the difference between the backup and the system it is restored onto as the two systems give it,
each line under the rule of the list of differences that explains it (E.23), under what the restore does with it, or
as not explained; a line is never dropped (ADR-0057, ADR-0071; module `compare`). It is computed twice: once before
the first question of the restore, after the backup is chosen and before phase A (a later run of the same restore
names the file instead), and once after phase C, as the report of the restore.

What is compared (the user's answer of 2026-11-29 for `/etc` and `var`):

Written beside the two files of every line (`compare.write`): `difference-<when>-summary.txt`, what the terminal shows; the lines of the text file are padded only up to the size, not to the longest path (ADR-0155).

| What | How | Lines |
|---|---|---|
| image | the name and the version of `image.json` against the booted deployment | a version that differs: taken (A3), or kept by the person's choice when they declined it at A3; a name that differs: not explained (A2 stops) |
| kargs | the tokens of `kargs.txt` against `rpm-ostree kargs` | a key of the rule `the arguments of this installation`; one only in the backup: taken (A5); one only here: not explained |
| account | by name: users and groups of `etc.tar` against `/etc` and `/usr/lib`, their numbers, the members of a group, the password of `shadow` | one only in the backup, a member or a password of the backup: taken (B6); a number, an account or a member only here, root's password: the rule `accounts` |
| etc | every entry of `etc.tar` against `/etc`, by sha256 of the content, mode and owner | a rule of the path; an entry the old diff marks `A` or `M`: taken, or `written by both systems` when the new diff marks it too, or kept by the person's choice; `D`: kept unless the person deletes it (B6); not in the old diff: `the defaults of the image`, or `changed by the new system only`; in the old diff and not in `etc.tar`: not explained |
| var | every entry of the backup's `var` snapshot against `/var`, one file system each (`rsync -x`): type, size and mtime (the quick check of rsync), the target of a link, mode, owner, xattrs | a rule of `var`; kept by `--var-keep`; only here: set aside by the exchange (B7); else taken; a nested subvolume: its row of `differences.json` |
| home | only what this system has and the backup does not, by path (the backup's `home` is the whole snapshot and is not walked) | set aside by the exchange (B5); a nested subvolume: its row |

After the restore, what was to be taken or set aside and still differs is not explained; the rules and the person's
choices stay what they were. The contents of `var` and `home` are compared in full only by T-diff (9.2).

**Shown.** The terminal gets one row per group with its count of paths and its size; the values of the image, the
kernel arguments and the accounts one by one; every line not explained, up to 50; and the larger groups of `/etc`,
`var` and `home` folded by directory (`compare.fold`, after dust and `git diff --dirstat`): at most 10 rows per
group, a directory opened where its weight splits into two children of 3 % or more of the group or along a chain of
one directory, never down to its files alone, and what is below 3 % in one row "… N more". The weight is the bytes,
or the count where the group holds none. **Written**: every line to `difference-before.txt` and `.json` (and
`-after`) in the progress directory (7.2), the text for people and the JSON for programs (the report of M15); a dry
run writes nothing.

---

