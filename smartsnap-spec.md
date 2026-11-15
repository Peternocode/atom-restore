# smartsnap: design specification

**Status:** draft 1, 2026-11-15. Supersedes the design sections of `smart-snap-report.en.md`, which remains as the discussion journal.
**Target system:** Bazzite (Fedora Atomic, ostree/bootc) on btrfs inside LUKS.

Every factual claim below carries one of three marks:

- **[host]** verified on the development machine on 2026-11-14/15;
- **[doc]** taken from upstream documentation or source code (see Appendix D);
- **[test]** an assumption that a named test in section 9 must confirm before the feature counts as done.

---

## 1. Summary

smartsnap is a thin command-line wrapper around btrbk. btrbk stays the engine for snapshots, incremental transfer and retention. smartsnap adds what btrbk does not do:

1. capture system state that lives outside the snapshotted subvolumes (`/etc`, image reference, kernel arguments, package and Flatpak lists);
2. run backups on events (hourly timer, backup disk plugged in) and report results and problems;
3. restore single paths from any snapshot, on any Linux system;
4. restore a full working state onto a freshly installed Bazzite.

Decisions that shape everything else:

| # | Decision |
|---|---|
| D1 | btrbk is the engine; smartsnap never reimplements send/receive or retention. |
| D2 | `home` and `var` are both snapshotted and sent. Snapshotting `var` is nearly free; it is insurance for state nobody wrote a recipe for. |
| D3 | A system is restored **from lists and recipes** (image, `/etc` diff, Flatpak list, container recipes) plus the `home` snapshot. From the `var` snapshot only explicitly named directories are taken. There is no automatic classification of `var` in version 1. |
| D4 | What goes into snapshots is decided per category by value, weight and recoverability (section 2.4). Heavy, re-downloadable data is excluded by placing it in nested subvolumes. |
| D5 | The backup disk is LUKS2 with two key slots: a passphrase the user knows and a key file on the encrypted system disk. |
| D6 | Disks are identified only by UUID after an explicit enrollment step. smartsnap never formats or writes to a disk it was not told to enroll. |
| D7 | Nothing is ever deleted automatically during a restore. Every destructive step is planned, shown, confirmed, verified, and leaves the previous state in place under a new name. |
| D8 | `list` and `restore path` run on any Linux with Python 3 and btrfs; the other commands refuse to run outside a supported Bazzite layout. |

---

## 2. Scope

### 2.1 Goals

- A backup that is as complete as practical: user data, system configuration, and the system state worth keeping.
- Restore onto a fresh installation using only the backup disk, which carries the tool itself.
- Backups driven by events rather than only by the clock, with visible success and failure.
- No changes to the OS image: no layered packages.

### 2.2 Non-goals

- Bit-identical reproduction of the old system. Applications are reinstalled at current versions.
- Rolling back the OS image. That is `rpm-ostree rollback` / `bootc rollback`.
- Restoring across different images (for example Bazzite to Kinoite). The image name must match (section 7.3).
- Installing Bazzite itself, partitioning, or dual-boot setup. A restore starts on an already installed system. The development machine dual-boots Windows [host]; reinstalling next to Windows follows the Bazzite dual-boot guide and is outside the tool.
- Remote (ssh) targets, cloud targets, multiple simultaneous targets.
- Application-consistent snapshots. Snapshots are crash-consistent, which is the same guarantee as a power cut.

### 2.3 Supported configuration

smartsnap checks these before any command other than `list` and `restore path`, and refuses to continue if one fails:

| Check | How |
|---|---|
| ostree/bootc system | `/run/ostree-booted` exists |
| root filesystem is btrfs with top-level subvolumes `home` and `var` | `btrfs subvolume list` on the pool |
| fstab mounts them by name | lines with `subvol=home` and `subvol=var` |
| pool top level (`subvolid=5`) is mounted at the configured path | `findmnt` |
| running as root | `os.geteuid()` |
| btrbk present and at least 0.32 | `btrbk --version` |

This layout has been the Fedora Atomic default for new btrfs installs since Fedora 36 [doc]. It is a default of the installer, not a guarantee of ostree, which is why it is checked.

### 2.4 Inclusion principle

| Category | Value | Weight | Recoverable elsewhere | Policy |
|---|---|---|---|---|
| Documents, dotfiles, `~/.var/app` | high | small | no | snapshot |
| Proton prefixes with saves (`steamapps/compatdata`) | high | medium | no | snapshot |
| Steam games, shader cache | low | very large | fully | nested subvolume, excluded |
| `~/.cache` | none | grows | fully | nested subvolume, excluded |
| VM disk images | case by case | very large, rewritten whole | varies | nested subvolume with no-CoW, excluded |
| Flatpak applications (`/var/lib/flatpak`) | low | ~9 GiB | almost fully | snapshot; restored from list, snapshot is the fallback |
| Container storage | depends on manual changes | medium | partly | snapshot; taken on request |
| Bluetooth pairings, fingerprints | medium | tiny | no | snapshot; offered when restoring onto the same machine |

---

## 3. Facts the design relies on

### 3.1 Layout

- Top-level subvolumes `root` (id 256), `home` (257), `var` (258); `/home` is a symlink to `var/home`; fstab mounts `home` at `/home` and `var` at `/var` by `subvol=` [host].
- `/etc` lives inside each ostree deployment in `root`. It cannot be a subvolume, because every deployment gets its own copy [doc].
- A snapshot does not descend into nested subvolumes; an empty directory appears in their place [doc].
- A mount holds a subvolume by id, so renaming a mounted subvolume does not disturb the running system; fstab resolves the name again at next boot [doc]. Exchanging two subvolume names atomically with `renameat2(RENAME_EXCHANGE)` while one is mounted: **[test T-swap]**.

### 3.2 Semantics of `/var`

- There is exactly one `/var`, shared by all deployments. OS updates and rollbacks do not touch it [doc].
- Content shipped in the image under `/var` is copied only when `/var` is empty (ostree since 2024.3) [doc]. An existing `/var` is never updated from the image.
- The directory skeleton is recreated at every boot by `tmpfiles.d` (99 entries in `rpm-ostree-autovar.conf` here) [host]. A missing directory heals itself; missing content does not.
- `/var/lib/rpm` and `/var/lib/selinux` are symlinks to `/usr/share/rpm` and `/etc/selinux` [host]. The SELinux module store therefore travels with `/etc`.
- System users are defined in the image (`/usr/lib/passwd`, 54 entries; `/etc/passwd` has 2) [host]. Numeric ids of system users can differ between image versions, so files in `var` owned by system users may need remapping (section 7.5).

### 3.3 Where state lives

| State | Location | Subvolume |
|---|---|---|
| OS image, kernel arguments | ostree deployment, bootloader entries | `root` |
| System configuration, SELinux store, NetworkManager connections | `/etc` | `root` |
| User files, app settings, Flatpak overrides, rootless containers | `/var/home` | `home` |
| System Flatpak apps and runtimes | `/var/lib/flatpak` | `var` |
| Rootful containers | `/var/lib/containers` | `var` |
| Bluetooth, fingerprints, misc. service state | `/var/lib/*` | `var` |
| Locally installed tools (btrbk, smartsnap) | `/var/usrlocal` | `var` |

### 3.4 btrbk behaviour (0.32.7) [doc, source read]

- btrbk has no restore mechanism; restore is manual send/receive plus a writable snapshot.
- Incremental backups continue after a restore if the received read-only snapshot stays in the snapshot directory on both sides and the working subvolume is created with `btrfs subvolume snapshot`, never with `btrfs property set ro false`.
- When a configured target is unreachable, btrbk **skips local snapshot cleanup** for that subvolume. With one config and an absent disk, hourly snapshots would accumulate without bound. Section 5.3 handles this with two configs.
- The latest snapshot common to source and target is always preserved when the target is reachable.

### 3.5 Other

- Bazzite images stay in the registry for about 90 days [doc]. Rebase by tag is the normal path; rebase by digest works only for recent backups.
- `snapper` and `btrfs-assistant` ship in the image, `snbk` does not [host]. `ujust configure-snapshots` can enable snapper on `/var/home`; it must stay disabled to avoid two tools managing snapshots of the same subvolume.
- `compress=zstd:1` from fstab is not in effect on any mount, because the kernel command line has only `rootflags=subvol=root` [host]; known Fedora Atomic issue [doc].

---

## 4. Architecture

```
            hourly timer                      udev: enrolled LUKS UUID appears
                 |                                        |
        smartsnap snapshot                          smartsnap send
          |            |                       |          |           |
       capture   btrbk (local.conf)     unlock+mount   btrbk (send.conf)   notify
          |            |                                  |
   /var/home/.smartsnap   <pool>/_btrbk_snap/      <disk>/bazzite_home, bazzite_var
```

### 4.1 Paths on the host

| Path | Content |
|---|---|
| `/usr/local/bin/smartsnap`, `/usr/local/bin/btrbk` | executables |
| `/etc/smartsnap/config.toml` | settings (section 5.1) |
| `/etc/smartsnap/btrbk-local.conf`, `btrbk-send.conf` | generated, never edited by hand |
| `/etc/smartsnap/keys/<luks-uuid>.key` | key file, root 0400 |
| `/var/lib/smartsnap/state.json` | last results of `snapshot`, `send` and `check` |
| `<pool>/.smartsnap-restore/` | restore progress, the fresh-system reference of 7.6, markers of the subvolume exchanges; on the pool top level, so it is inside neither `home` nor `var` and stays visible from every version of them; root 0700 |
| `/var/home/.smartsnap/capture/` | capture bundle, root 0700, inside the `home` subvolume so it travels with every `home` snapshot |
| `/var/mnt/btr_pool` | pool top level, from fstab |
| `/run/smartsnap/target` | backup disk mount point, exists only during `send` |

### 4.2 Layout of the backup disk

```
LUKS2 (label smartsnap-backup)
└─ btrfs (label smartsnap-backup, mounted with compress=zstd:3,noatime)
   ├─ .smartsnap-target        marker: target id, creation date
   ├─ README.txt               how to open the disk and read snapshots without the tool
   ├─ smartsnap/               smartsnap, btrbk, config.toml, unit templates
   ├─ bazzite_home/            home.<timestamp> ...
   └─ bazzite_var/             var.<timestamp> ...
```

`smartsnap/` is refreshed at the end of every successful `send`.

---

## 5. Backup

### 5.1 Configuration

`/etc/smartsnap/config.toml`:

```toml
pool = "/var/mnt/btr_pool"
snapshot_dir = "_btrbk_snap"
subvolumes = ["home", "var"]
user = "pedro"                      # receives notifications; owner check on restore

[retention]
local  = "24h 14d 4w"               # must cover the longest expected disk absence
target = "14d 8w 6m"

[check]
max_backup_age_days = 7
min_free_local_gib  = 30
min_free_target_gib = 30

[budget]                            # section 5.8
local_history_gib = 100             # space on the SSD that snapshots may hold
spike_days        = 1               # notify when one interval uses this many days of allowance

[[target]]
luks_uuid = "…"
btrfs_uuid = "…"
name = "disk-a"

[[exclude]]                          # nested subvolumes, recreated empty on restore
path = "/var/home/pedro/.local/share/Steam/steamapps/common"
nocow = false
```

### 5.2 One-time preparation (`smartsnap install`, `smartsnap disk enroll`)

`install`:

1. Run the checks of section 2.3, except the one for btrbk (the command that puts btrbk on a system cannot require it first; it checks btrbk itself, see 2). Report, but do not silently fix, a wrong UUID in the pool's fstab line.
2. Copy `smartsnap` and `btrbk` to `/usr/local/bin`: the running single file (the command must be started from the built file, not from the sources), and the `btrbk` script found next to it (on the backup disk); without one next to it, an installed btrbk of at least 0.32 is kept. Details: Appendix E.11.
3. Write `config.toml` if absent. If it exists (`exclude add` creates it with a single entry), add the keys that are missing, for example `user` taken from `SUDO_USER`, by inserting them before the first table header: a top-level key placed after a table would belong to that table. Existing values, comments and tables are never changed, and an existing file is never taken for a complete one. Generate both btrbk configs, install and enable the units.
4. Warn if snapper has a config for `/var/home`, and if compression is not active.
5. If the earlier `btrbk.timer` is enabled, say so and ask before `systemctl disable --now btrbk.timer`; its unit files and `/etc/btrbk/btrbk.conf` are left as they are. Two schedules must not run at once.
6. List files larger than 1 GiB inside the configured subvolumes, largest first (on the development machine: the 8.6 GiB ISO, appendix A #5), and suggest `exclude add`. The hourly timer is enabled only after the user confirms; `exclude add` is therefore implemented before `install` enables anything. `install` writes the timers but enables only on `--enable-timers`, and only those whose command is implemented (E.11; both are, since E.13).

`disk enroll <device>`:

1. Print what is on the device: partitions, filesystems, labels, used space. Refuse if anything on it is mounted.
2. Require the user to type the device's size and model to confirm. There is no `--yes` for this step.
3. Create LUKS2; slot 0 is a passphrase entered twice; slot 1 is a generated key file stored under `/etc/smartsnap/keys/`.
4. Create btrfs, the directory layout of section 4.2, the marker and README.
5. Add a `[[target]]` entry, install the udev rule, reload udev.
6. Print a reminder to store a LUKS header backup of both disks off-machine.

A disk that was never enrolled is ignored, whatever it contains.

### 5.3 btrbk configuration

Two generated files share everything except targets.

`btrbk-local.conf` (hourly; snapshots and local cleanup, no target):

```
transaction_log         /var/log/btrbk.log
lockfile                /run/lock/btrbk.lock
timestamp_format        long
snapshot_create         onchange
snapshot_preserve_min   2d
snapshot_preserve       24h 14d 4w

volume /var/mnt/btr_pool
  snapshot_dir _btrbk_snap
  subvolume home
  subvolume var
```

`btrbk-send.conf` (on plug-in; adds):

```
incremental             yes
target_preserve_min     no
target_preserve         14d 8w 6m

  subvolume home
    target /run/smartsnap/target/bazzite_home
  subvolume var
    target /run/smartsnap/target/bazzite_var
```

Why two files: with a single file and the disk absent, btrbk skips local cleanup (section 3.4). With two files, local cleanup always runs. The cost is that the local config does not know which snapshot is the common parent, so the incremental chain survives only while local retention covers the time since the last send. With `4w` of weekly snapshots, a disk absent for more than four weeks causes one full transfer and no data loss. `smartsnap check` warns long before that. **[test T-chain-absence]**

Open detail: btrbk 0.32.7 has `send_compressed_data`; whether to enable it instead of recompressing on the target is decided after reading `btrbk.conf(5)` and measuring in the VM.

### 5.4 Capture bundle

`smartsnap capture` runs immediately before each local snapshot and rewrites `/var/home/.smartsnap/capture/`:

| File | Content |
|---|---|
| `manifest.json` | bundle format version, smartsnap version, timestamp, hostname |
| `etc.tar` | `tar --numeric-owner --selinux --acls --xattrs --xattrs-include='*' --format=posix --sort=name --pax-option=delete=atime,delete=ctime --exclude=etc/smartsnap/keys -C / -c -f - etc` (why: Appendix E.1) |
| `etc-diff.txt` | `ostree admin config-diff` |
| `image.json` | `rpm-ostree status --json`: image reference, digest, version, layered packages |
| `kargs.txt` | `rpm-ostree kargs` |
| `machine.json` | DMI vendor/board/product UUID, Bluetooth adapter addresses, user name, UID, GID |
| `usr-lib-passwd`, `usr-lib-group`, `etc-passwd`, `etc-group` | copies of `/usr/lib/passwd`, `/usr/lib/group`, `/etc/passwd`, `/etc/group` (section 7.5 reads them as "captured `passwd`/`group`") |
| `flatpak-system.txt`, `flatpak-user.txt` | application ids with remote and branch |
| `subvolumes.json` | nested subvolumes inside `home` and `var`, with the no-CoW flag |
| `fstab`, `crypttab` | for reference only; never restored |

Directory and files are root-owned, mode 0700/0600: the bundle contains `/etc/shadow` and Wi-Fi keys.

Container recipes (`distrobox assemble` ini files) are user-maintained files in `home`; capture records their paths if `config.toml` lists them, and does not generate them.

### 5.5 Units

| Unit | Trigger | Action |
|---|---|---|
| `smartsnap-snapshot.timer` | hourly, `Persistent=true` | `smartsnap snapshot` = `capture` + `btrbk -c btrbk-local.conf run` |
| `smartsnap-send.service` | udev: `ENV{ID_FS_TYPE}=="crypto_LUKS", ENV{ID_FS_UUID}=="<uuid>"` sets `SYSTEMD_WANTS` | `smartsnap send` |
| `smartsnap-check.timer` | daily | `smartsnap check` |
| `smartsnap-notify@.service` | `OnFailure=` of the three above | notification with the failed unit's last log lines |

`smartsnap send`, in one process with cleanup in `finally`:

1. Take the lock; find the enrolled device by UUID.
2. `cryptsetup open --key-file`; mount at `/run/smartsnap/target` with `compress=zstd:3,noatime`.
3. Verify the marker file matches the enrolled target; abort if not.
4. `btrbk -c btrbk-send.conf clean` (remove incomplete backups from an interrupted run), then `resume`.
5. Refresh `smartsnap/` on the disk; write the result to `state.json`.
6. Unmount, `cryptsetup close`, notify ("safe to unplug" or the error).

Unlocking and mounting inside the tool, rather than through crypttab and mount units, keeps the whole sequence in one testable place. **[test T-plug]**

### 5.6 Notifications and monitoring

- Every result is logged to the journal and recorded in `state.json`; `smartsnap status` shows it. Desktop notifications are best effort on top of that.
- Delivery from a root service: `runuser -u <user> -- env DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/<uid>/bus notify-send …`; skipped silently when the user has no session. **[test T-notify]** (SELinux may interfere.)
- `smartsnap check` warns when: the newest backup **on any enrolled disk** is older than `max_backup_age_days` (each disk is judged by its own last success and named in the message); free space on the pool or, from the last recorded value, on a disk is below the threshold; the hourly timer has not succeeded for a day.
- **State is kept per disk.** `state.json` has a `local` entry (last snapshot, pool usage and rate) and `targets.<luks-uuid>` entries (name, last attempt, last success, snapshots sent, used and free bytes after the last send, recorded rate of change). `check`, `status` and the budget of 5.8 read a disk's figures only from its own entry. With two disks used in turn, the one in the cabinet is judged by its own last success, not by the other's; an enrolled disk without an entry is reported as "never backed up", not skipped.
- btrbk prunes by age, not by size, and btrfs quotas are deliberately not used. The free-space warning is the only guard against a full disk.

### 5.7 Exclusions

`smartsnap exclude add <path> [--nocow]` turns a directory into a nested subvolume: create a new subvolume beside it, move the content with `cp -a --reflink=always`, swap, remove the old directory after verification. The entry is stored in `config.toml` and appears in `subvolumes.json`, so a restore can recreate it empty. Details, checks and measurements: Appendix E.9.

**What is excluded in version 1.** Exclusions are added by hand; there is no built-in catalog of known heavy locations (decision of 2026-11-15, see Q15). The expected set is small:

| Path | When | Note |
|---|---|---|
| `~/.local/share/Steam/steamapps/common`, `…/steamapps/shadercache` | before the first game is installed: create the directories empty with Steam closed, then exclude | `steamapps/compatdata` and `userdata` hold saves and settings and stay in the snapshots |
| `~/.cache` | from a text console without a graphical session | in a running session the directory is always in use and the busy check refuses; this is expected |
| `~/NoBackup` | at installation | one shared place for the user's own bulky, replaceable files (ISO images, large downloads, drafts). CoW stays on |
| a directory for VM disk images | when the first VM is created (M4) | separate from `~/NoBackup`, with `--nocow` |

Two kinds of exclusion, handled differently:

- **Directories a program knows** are excluded in place. Moving them into a shared subvolume behind a symlink is not done: programs delete and recreate cache directories, Steam and Flatpak sandboxes dislike links leading outside, and a restore would have to recreate the links as well.
- **The user's own files** go into `~/NoBackup`. The name says what happens to the content; it is not tied to the tool.

Safeguards that are part of version 1:

- `exclude add` warns and asks for confirmation when the path is a Steam directory at or above `steamapps` (it would take `compatdata` and `userdata` out of the backup). This is one hard-coded rule, not a catalog.
- `check` verifies that every recorded exclusion is still a subvolume. A program that deletes and recreates its directory turns it back into a plain directory, which silently returns to the snapshots; `check` warns and names the path.
- A restore puts a short `NOT-BACKED-UP.txt` into every recreated empty subvolume (step B4), so an empty directory is not mistaken for lost data.
- Anything not excluded in advance is caught by measurement: the change-rate notice of 5.8 names the files, and one `exclude add` deals with them.

### 5.8 Retained data ("ballast")

A snapshot costs only what changed since the previous one, but everything deleted or overwritten stays allocated until the last snapshot referencing it expires. A large file therefore has inertia equal to the retention window: up to 4 weeks locally and 6 months on the target with the defaults, even if it existed for one hour. Files rewritten in place (VM images, databases) add new ballast with every snapshot.

btrfs snapshots have no exclude patterns; the subvolume is the only unit of exclusion [doc]. The available counter-measures, and what smartsnap does with each:

| Measure | Effect | In smartsnap |
|---|---|---|
| Nested subvolume for bulky, low-value data | keeps ballast out entirely | `exclude add` (5.7): known program directories in place, `~/NoBackup` for the user's own bulky files, a separate no-CoW directory for VM disks |
| Retention length | bounds how long ballast stays | `[retention]` in `config.toml`; documented as the inertia setting |
| Change-rate budget | turns "space for history" and "retention" into one allowed rate, and warns when the measured rate exceeds it | see "Budget" below |
| Visibility after the fact | shows how much history costs | `status` shows pool usage recorded after each snapshot and its trend; `smartsnap space` runs `btrbk extents diff` for exact per-snapshot exclusive sizes (slow, on demand) |
| Free-space guard | prevents a full disk | `check` thresholds (5.6) |
| Deleting the snapshots that hold a file | frees the space, loses that part of history | manual, documented; `space` identifies which snapshots to delete |

**Budget.** There is no fixed file-size threshold. For each tier (local pool, each target) smartsnap derives an allowed rate of change:

```
allowed_rate = history_budget / retention_window
```

- `history_budget` for a target is its capacity minus the size of the live data minus the reserve. For the local pool it is the configured `local_history_gib`, because the SSD is shared with data that grows on its own.
- `retention_window` is the longest period in the tier's retention setting (4 weeks locally, 6 months on the target with the defaults).
- `allowed_rate × window` is an upper bound on retained data: thinning of snapshots releases data that was created and removed between two kept snapshots, so real usage is lower. The bound is used for prediction; the recorded pool usage is the truth.

Measurement, per snapshot and subvolume: the amount of data written since the previous snapshot, from `btrfs subvolume find-new <snapshot> <previous generation>` (sum of extent lengths). This counts files rewritten in place, which a search by file size would miss, and does not see excluded subvolumes. For a target the growth of used space after each `send` is an independent check. **[test T-ballast]**

Reporting:

- `status` shows, per tier, the 7-day average rate against the allowed rate, and the projected date at which the tier fills up at the current rate.
- `snapshot` notifies when one interval alone consumes more than `spike_days` (default 1) of the tightest tier's daily allowance. The notification names the files that account for most of it, taken from the same `find-new` output, and the retention they will get. A file is "large" only relative to the budget.
- `check` warns when the 7-day average exceeds the allowed rate of any tier.
- The first full transfer to a target is excluded from the rate.

Deliberately not done:

- **Quota-based automatic pruning** (snapper's `SPACE_LIMIT`/`FREE_LIMIT`, which rely on qgroups): btrbk has no equivalent, and deleting history automatically conflicts with D7. See Q11.
- **Editing snapshots** (make writable, delete the file, make read-only): a snapshot that served as a send parent must stay identical to its copy on the target, otherwise later incremental transfers are unreliable [doc].
- **Deduplication and defragmentation**: deduplication does not release retained data; defragmentation breaks sharing with snapshots and multiplies usage.

---

## 6. Restoring a path

`smartsnap list [--backup-root DIR]` prints snapshots with date, subvolume, image version from the bundle, and location (local or target).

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
2. Boot it, open the backup disk with the passphrase, mount it.
3. Run `<mount>/smartsnap/smartsnap restore system --backup-root <mount>`.

### 7.2 Properties of the procedure

- **Resumable.** Progress is stored in `<pool>/.smartsnap-restore/state.json`, never under `/var`: B7 exchanges `var`, and anything written to `var` after its snapshot would stay in the old version and show stale progress after the reboot. Before an exchange the state records the ids of both subvolumes; after a crash the next run decides whether the exchange happened by looking at which id the name now has, not by trusting a marker, then writes the marker. Rerunning the same command continues after a reboot. The restore needs the pool mounted; the checks of B1 fail early if it is not.
- **Plan first.** Each phase prints what it will do and waits for confirmation. `--dry-run` prints all phases and changes nothing.
- **Verify each step.** A step whose result cannot be verified stops the run, stating what was done and where the previous state is.
- **Nothing deleted.** Replaced subvolumes remain as `home.before-restore.<ts>` and `var.before-restore.<ts>`.

### 7.3 Phase A: operating system

| Step | Action | Verify |
|---|---|---|
| A1 | Choose a backup run; the same timestamp is used for `home` and `var` | both snapshots and a readable bundle exist |
| A2 | Compare the image name in `image.json` with the booted one | names equal, else stop (non-goal) |
| A3 | If the version differs and the user wants the old one: `rpm-ostree rebase` to the recorded tag; digest only on request | staged deployment shows the reference |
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
| B7 | `var`: section 7.5; skipped entirely when nothing is selected | as listed there |
| B8 | Check every fstab line resolves and each `subvol=` exists | — |
| B9 | Reboot | — |

If `mv -T --exchange` is unavailable or T-swap fails, B5 falls back to two plain renames with a `syncfs` between them; the window in which `home` does not exist is harmless on a running system and is closed before reboot.

### 7.5 Directories taken from `var`

Nothing is taken unless selected. The tool offers this list and accepts additional paths:

| Directory | Offered when |
|---|---|
| `lib/flatpak` | always, as an alternative to installing from the list (replaces the directory; followed by `flatpak update`) |
| `lib/containers` | always; replaces the directory |
| `lib/bluetooth`, `lib/fprint`, `lib/boltd` | DMI and Bluetooth address in `machine.json` match this machine |
| `usrlocal` | always |

Never taken, with or without request: `lib/rpm-ostree`, `lib/rpm-ostree-countme`, `lib/systemd`, the symlinks `lib/rpm` and `lib/selinux`, `cache`, `tmp`, `home`.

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

**For every other entry marked `A` or `M` in the old diff**, the default is chosen by comparing with the fresh system:

| In the fresh diff | Content on the fresh system | Default |
|---|---|---|
| absent | absent or equal to the image default | **take**: the system does not create such a file by itself, so the user did |
| present | identical to the old file (content and mode) | skip: nothing to transfer |
| present | different | **keep the new file** and list it in the plan; exception: known user settings (`locale.conf`, `vconsole.conf`, `X11/xorg.conf.d/00-keyboard.conf`), where the default is take. Network profiles are deliberately not in this list: a profile that exists on both systems differs in its internal id, so the new one is kept, while a profile that exists only on the old system is taken by the first row. `localtime` is also not in the list: the fresh installation sets its own, and the plan shows the difference |

The plan lists "take" entries, differing entries (with both default and reason) and the never-transferred groups as counts only. **Every file can be switched individually**, not only a group.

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

**Not known yet [test T-etc-fresh, Q14]:** that the fresh diff contains most of the generated files. Files the system creates only later (on first boot of a service, or at runtime) are absent from it and would be taken. If the measurement on the base VM image shows this, such patterns move into the never-transferred groups.

Followed by `restorecon -R /etc`.

### 7.7 Phase C: after the reboot

| Step | Action |
|---|---|
| C1 | `restorecon -R` on directories taken into `/var` |
| C2 | Install system Flatpaks from `flatpak-system.txt` that are missing, unless `lib/flatpak` was taken |
| C3 | Print the commands to recreate containers from the recorded recipes; they run as the user |
| C4 | `smartsnap install`, re-enroll the same disk without formatting (adds a new key file to slot 1), first backup |
| C5 | Report: `systemctl --failed`, `rpm-ostree status`, `flatpak list`, `podman ps -a`, and whether the first `home` transfer was incremental |

---

## 8. Command-line contract

```
smartsnap install [--enable-timers] [--yes]
smartsnap disk enroll <device> [--name NAME] [--passphrase-file FILE] | disk adopt <device> | disk list
smartsnap exclude add <path> [--nocow] [--keep-old] [--yes] | exclude list
smartsnap capture
smartsnap snapshot
smartsnap send
smartsnap check
smartsnap status [--json]
smartsnap space
smartsnap list [--backup-root DIR] [--json]
smartsnap restore path <path> [--date D] [--from local|target] [--to DIR] [--backup-root DIR]
smartsnap restore system --backup-root DIR [--date D] [--dry-run]
```

`disk adopt` registers an already formatted smartsnap disk on a new installation (step C4).

Exit codes: `0` success; `1` operation failed; `2` usage error; `3` precondition not met (unsupported layout, not root, disk absent); `4` user declined a confirmation; `5` verification after a step failed, system left in the documented intermediate state.

Implementation constraints:

- Delivered as one executable file, standard library only, Python 3.9 or newer (the image has 3.14 [host]; older systems matter for `list` and `restore path`). The source is a package in `src/smartsnap/`; the delivered file is a zipapp built from it by `tools/build.py` (decided 2026-11-15, see E.10).
- All external commands go through one runner that logs the command line, supports dry-run, and never uses a shell.
- No command besides `disk enroll` can format anything; no command deletes a subvolume.

---

## 9. Testing

### 9.1 Levels

1. **Unit tests, no root.** Parsing of `config-diff`, `rpm-ostree status`, `lsblk`, btrbk snapshot names; snapshot selection by date; `/etc` filter; id remapping; machine match; plan rendering. Run against fixture files and directory trees.
2. **VM integration.** Bazzite in QEMU/KVM with two virtual disks, driven over SSH. QEMU runs in a rootless container; no host packages and no host root. VM disks live in a nested no-CoW subvolume excluded from snapshots.
3. **Host, non-destructive only.** `capture`, `snapshot`, `send` to a real USB disk, `restore path --to <scratch>`, `restore system --dry-run`. A real `restore system` is never run on the working machine.

The base VM image is produced once by running the real Bazzite installer (LUKS, default btrfs layout) and kept as a qcow2 backing file; each test starts from an overlay.

### 9.2 Named tests

| Id | Checks |
|---|---|
| T-swap | Exchange of mounted `home`/`var` with `mv -T --exchange`; next boot mounts the new subvolumes |
| T-chain | After `restore system`, the next `home` send is incremental |
| T-chain-absence | Snapshots continue and are pruned with the target absent; chain survives an absence shorter than local retention; a longer absence produces a full send, not an error |
| T-plug | Attaching the enrolled disk starts `send`; detaching mid-transfer leaves a state that the next run cleans up |
| T-notify | A notification reaches a logged-in desktop session; no error without a session |
| T-foreign | An unenrolled disk, and a disk with a wrong marker, are never written to |
| T-etc | One file for every row of the 7.6 tables behaves as specified: never-transferred group, absent from the fresh diff (taken), identical (skipped), different (kept, listed), known user setting that differs (taken), and **a file changed both by the system and by the user** (for example `NetworkManager/system-connections/Wired connection 1.nmconnection`, which differs only in `connection.uuid` and `connection.timestamp`, so the old one is treated as equal and nothing is offered; **and a profile of the same name on both systems that differs in `[ipv4] dns`**, the AmneziaVPN case: the new file is kept, the plan lists `ipv4.dns` with its value, hides a `psk` in the same file, and the switch for that one file takes the old one); a directory entry with children is handled as one item; a `D` entry is listed only; labels are correct after `restorecon` |
| T-etc-fresh | On the base VM image, the fresh `config-diff` contains most of the 79 non-decision files of the recorded diff (E.7); the list of those that it lacks decides which patterns move into the never-transferred groups (Q14) |
| T-ids | A deliberately shifted system UID in a taken `var` directory is detected and remapped |
| T-full | End to end: populate (Flatpak, rootful container, `/etc` edits, files), back up, replace the system disk, reinstall, restore; assert files, container start, no failed units |
| T-other-machine | Same as T-full with different DMI values; hardware-bound directories are not offered |
| T-portable | `list` and `restore path --backup-root` on a non-Bazzite live system |
| T-ballast | The rate from `find-new` matches the growth of used space within a tolerance; a new large file and an in-place rewrite of an existing file both raise it and are named in the notice; writes inside an excluded subvolume do not; deleting the file frees space only after the holding snapshots are gone |
| T-exclude-guard | `exclude add` on a Steam directory at or above `steamapps` asks for confirmation; `check` warns when a recorded exclusion has become a plain directory; a restore leaves `NOT-BACKED-UP.txt` in each recreated subvolume |
| T-resume | Kill `restore system` between steps; rerun completes without repeating finished steps |

Not covered by the VM: Secure Boot MOK enrollment, the nvidia driver, real Bluetooth pairings, hardware-specific kernel arguments, real USB behaviour (covered on the host by T-plug with a real disk).

---

## 10. Milestones

| # | Content | Done when |
|---|---|---|
| M0 | Host fixes by the user: pool UUID in fstab; list nested subvolumes; read `/etc/crypttab`; locate AmneziaVPN settings | open questions Q1–Q3 answered |
| M1 | Skeleton, command runner, preflight, `capture`, unit tests | bundle produced on the host; level-1 tests pass. **Status 2026-11-15: done.** 98 unit tests pass; a real `sudo smartsnap capture` produced a bundle of 15 files with no warnings; all non-synthetic fixtures are recordings. New open question from the recorded diff: Q13 (needed before M5) |
| M2 | `install`, `disk enroll`, generated btrbk configs, units, `send`, `check`, notifications, `exclude` | T-plug, T-foreign, T-notify pass on the host with a real disk |
| M3 | `status`, `list`, `restore path` | T-portable passes; a file and a `var` directory restored on the host |
| M4 | VM harness | base image built; a no-op test runs unattended |
| M5 | `restore system` | T-swap, T-chain, T-chain-absence, T-etc, T-ids, T-resume, T-full, T-other-machine pass |
| M6 | README on disk, user documentation, one supervised drill of level 3 | drill completed and written up |

### 10.1 Where to start

M0 and M1 are independent and start in parallel; nothing in M1 needs the answers from M0.

M0, run by the user (results go into Appendix A):

```
sudo btrfs subvolume list /var/mnt/btr_pool
sudo cat /etc/crypttab
sudo sed -i 's/^UUID=b9b80d18-072c-45b0-b7c7-df942d5f3c1b \/var\/mnt\/btr_pool/UUID=fb6940c7-716a-4e33-8975-a1384c9c7ae1 \/var\/mnt\/btr_pool/' /etc/fstab
distrobox enter --root vpn-root -- sh -c 'find / -xdev -iname "*amnezia*" 2>/dev/null'
```

M1, first working session:

1. `git init` in the project directory; ignore `*.iso` and VM images.
2. Repository layout:

   ```
   smartsnap            development launcher: runs src/ in place (`sudo ./smartsnap capture`)
   src/smartsnap/       the package; unit and README templates are embedded as strings (E.10)
   tools/build.py       builds build/smartsnap, the single-file zipapp that is installed and put on the disk
   tests/               unittest modules (standard library only; nothing to install on the host)
   tests/fixtures/      captured outputs of rpm-ostree, ostree, lsblk, btrfs, findmnt
   smartsnap-spec.md
   ```

3. Order of implementation inside M1: command runner with dry-run and logging → argument parser with all commands of section 8 as stubs returning exit code 3 → preflight (2.3) → `capture` (5.4) → tests for the parsers.
4. Fixtures are recorded from this machine once; commands that need root are run by the user and their output saved to `tests/fixtures/`.

Development workflow: the assistant has no root on the host. Code that needs root is exercised either by the user running `sudo ./smartsnap <command>` and pasting the output, or in the VM from M4 on. For that reason M4 may be pulled forward to directly after M1 if the back-and-forth becomes slow.

Details intentionally left to implementation, to be written into this document when they are fixed: full text of the unit files and the udev rule, JSON schemas of `manifest.json`, `machine.json`, `subvolumes.json` and `state.json`, wording of notifications.

---

## 11. Open questions

| # | Question | Closed by |
|---|---|---|
| Q1 | Which nested subvolumes exist now? **Answered 2026-11-15: none** inside `home` or `var`; top level holds `root`, `home`, `var` and three `home` snapshots in `_btrbk_snap` (`1557`, `1600` from 14 Nov and `20261115T0002` from the old daily timer) | `sudo btrfs subvolume list /var/mnt/btr_pool` (M0) |
| Q2 | **Partly answered 2026-11-15.** The installation lives inside the container, that is in `/var/lib/containers`: `/opt/AmneziaVPN`, the unit `/etc/systemd/system/AmneziaVPN.service` with its enabled symlink, `/usr/local/bin/AmneziaVPN`, `/var/log/AmneziaVPN`. None of these paths is in the host's `config-diff`, which agrees. The search used `find -xdev`, which cannot see the host `home` bind-mounted into the container, so where the profiles and keys are was open. A search of the host `home` found `~/.config/AmneziaVPN.ORG/AmneziaVPN.conf` together with the autostart entry, launchers and icon: the client profiles are in `home` and therefore in every `home` snapshot. The file's content was not opened, so it is still unknown whether the keys are in it and whether the service inside the container keeps anything of its own. For `lib/containers` this means that on this machine a working AmneziaVPN comes back only with the container (or with the recipe and the installer). Original question: Where does the AmneziaVPN service keep its settings: in `home` or inside the rootful container? Decides whether `lib/containers` is taken by default on this machine | inspection inside `vpn-root` (M0) |
| Q3 | **Answered 2026-11-15:** one line, `luks-b9b80d18-… UUID=b9b80d18-… none discard,x-initrd.attach` (passphrase at boot, no key file). It is never transferred (7.6) and needs no special handling. Original question: What does the current `/etc/crypttab` contain? | `sudo cat /etc/crypttab` (M0) |
| Q4 | Does `mv -T --exchange` work on mounted subvolumes on this kernel? | T-swap |
| Q5 | Does btrbk treat an absent target path exactly as read from the source (cleanup skipped)? Confirms the need for two configs | T-chain-absence, comparing one and two configs |
| Q6 | `send_compressed_data` or recompression on the target? | man page, measurement in VM |
| Q7 | Does `runuser` + session bus work under SELinux from a system service? | T-notify |
| Q8 | Which partition layout does the current live-ISO installer produce by default? | building the base VM image (M4) |
| Q9 | Fix compression via `rootflags`? One report of a broken system after this change | try in the VM first; separate from smartsnap |
| Q10 | Which filesystem features does a fresh `mkfs.btrfs` enable, and what is the oldest kernel that can mount the backup disk? | `btrfs inspect-internal dump-super` on the enrolled disk; T-portable |
| Q12 | Is `btrfs subvolume find-new` accurate and cheap enough as the hourly measure of written data (output format, cost on a large `home`, behaviour with reflinked copies)? Fallback: growth of pool usage between snapshots, corrected for snapshot expiry | T-ballast |
| Q13 | **Decided 2026-11-15: option (c), with the default taken from a comparison with the fresh system's own diff (7.6).** The question was: how should 7.6 choose files from `config-diff`? The recorded diff (E.7) shows that a never-list of 12 files leaves 79 mostly generated files. Options: (a) extend the never-list by pattern for the groups of E.7; (b) invert to an allowlist of path prefixes; (c) hybrid: never-list for the groups that are always wrong (accounts, install-specific, image bookkeeping, policy store, runtime state), and the rest shown grouped in the plan for confirmation. Recommendation: (c), default action "take" for unlisted files, because an allowlist would silently drop user changes in places nobody thought of (`sudoers.d`, `ssh`, `udev/rules.d`, `sysctl.d`) | closed by decision; the assumption behind it is Q14 |
| Q14 | Does a fresh installation's `config-diff` contain most of the 79 generated files of the recorded diff (E.7)? Assumed, not checked: some files appear only after a service first runs | T-etc-fresh on the base VM image (M4/M5) |
| Q15 | Should a later version ship a catalog of known heavy locations and propose exclusions at installation? Deferred on 2026-11-15 as over-engineering for one machine whose exclusions are Steam and caches. Reasons to revisit: other people use the tool and do not know what to exclude, or the change-rate notices keep pointing at the same kinds of directories (for example build directories in projects). If revisited, add sources in order of cost: conventions (`~/.cache`, Flatpak `cache` directories), asking the programs (Steam `libraryfolders.vdf`, `podman info`, libvirt pools), `CACHEDIR.TAG` markers, hand-written entries. Knowing a program's path does not say what is disposable: on the development machine the Flatpak list accounts for under 1 GiB of 14 GiB in `home` | decide after M6 from real usage |
| Q11 | Should a later version prune old snapshots automatically when free space runs out, never touching the latest common parent? | decide after M6 from real usage; needs no quotas, only free-space readings |

---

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
| 3 | existing `btrbk.timer` (daily, `home` only, target under `/run/media`) | replaced by smartsnap units in M2 |
| 4 | the previous backup disk is unencrypted and is not used further; a different disk will be enrolled | `disk enroll` |
| 5 | an 8.6 GiB ISO sits in the project directory inside `home` and is in every snapshot | move to an excluded subvolume with the VM disks |

Device names are not stable: `sda` was the backup disk on 14 Nov and a different NTFS disk on 15 Nov. Only UUIDs are used.

## Appendix B. Decision log

| Topic | Earlier position | Current position | Reason |
|---|---|---|---|
| Own program | not needed, units suffice | thin wrapper | no tool automates restore onto a fresh install |
| snapper | would need layering | present in image, still not used | `snbk` absent; `snbk restore` covers snapshots only |
| `var` on restore | take everything except automatically detected exceptions | lists and recipes; named directories only | classification is the riskiest part; little of `var` is irreplaceable |
| `lib/selinux` | ask the user | not a `var` matter | symlink to `/etc/selinux` |
| Image on restore | digest first, tag as fallback | tag first | ~90-day registry retention |
| btrbk config | one file | local and send files | cleanup is skipped while a target is absent |
| Disk unlock | crypttab + mount unit | inside `smartsnap send` | one testable sequence; pattern could not be confirmed from documentation |
| Key for backup disk | key file on the system disk | key file plus passphrase slot | key file is lost together with the system disk |
| Capture location | `~/.system-backup` | `/var/home/.smartsnap/capture`, root-only | contains secrets; not tied to one user |
| Compression fault | caused by the fstab UUID error | `rootflags` | observed mount options |
| Choosing exclusions | catalog of known heavy locations proposed at installation | added by hand; one guard for Steam, `check` for reverted exclusions, measurement for the rest | the catalog solves a problem this machine does not have (Q15) |
| Bulky user files | one excluded "scratch" subvolume, also for VM disks | `~/NoBackup` without no-CoW; VM disks get their own no-CoW directory | no-CoW disables checksums and compression, which ISO images and downloads do not need |
| Incremental chain after restore | unknown | continues for `home`; full for `var` | btrbk README |
| Choosing `/etc` files | the never-list of 7.6 only | never-list for always-wrong groups, plus a default per file from a comparison with the fresh system's own `config-diff` | the recorded diff has 79 non-decision files besides about a dozen decisions; a confirmation of 79 lines gets "yes" without reading |
| Where restore state lives | `/var/lib/smartsnap/state.json` | `<pool>/.smartsnap-restore/` | B7 exchanges `var`; state written to it after the snapshot would be lost; the pool top level is outside both exchanged subvolumes |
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

The ecosystem treats the OS as reproducible from the image and `/var` as opaque user data, and recommends file-level backup. What to carry over from `/var` to a new installation is specified nowhere; a general tool would have to answer that for arbitrary systems. smartsnap avoids the question by restoring from lists and taking named directories only.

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

## Appendix E. Implementation notes (fixed during M1)

### E.1 Capture bundle

- **All collectors are read-only.** `collect_bundle` gathers every file in memory, running only read-only commands; `write_bundle` is the only step that touches the disk. `--dry-run` therefore runs the collectors and skips the write. `etc.tar` is 49 MiB on the development machine (the first real run, 2026-11-15; a non-root run reads only part of `/etc` and under-reports), which is small enough to hold as a tar stream.
- **Atomic replacement.** Files are written to `capture.new` (mode 0600, directory 0700, `fsync`), then the old `capture` is renamed to `capture.old`, `capture.new` takes its place, and `capture.old` is removed. A failure at any earlier point leaves the previous bundle untouched. The parent directory is created with mode 0700 only if it does not exist; an existing parent is never chmodded (a first version did that and turned `/tmp` into 0700 when `--bundle-dir /tmp/x` was used; regression test `test_existing_parent_is_never_chmodded`). The bundle directory itself is always 0700. Stale `.new`/`.old` directories from an interrupted run are removed at the start; a symlink in their place is refused.
- **`etc.tar` excludes `etc/smartsnap/keys`.** This is a clarification of 5.4. Section 7.6 already forbids restoring key files, and appendix B says the key file is meant to be lost with the system disk, so a copy inside every backup would only widen exposure. `tar` exit status 1 ("file changed as we read it") is accepted with a warning; 2 or higher fails the capture.
- **`etc.tar` is deterministic.** With `--xattrs` GNU tar writes pax headers that carry `atime` and `ctime`; both move when a file is merely read (relatime updates atime about once a day) or its metadata is touched, so the hash would change without any change of `/etc` and the "unchanged" check below would never hold. Measured on 2026-11-15 (tar 1.35): changing only the atime of one file changed the hash; with `--pax-option=delete=atime,delete=ctime` it does not, while a change of content, of mtime or of mode still does; SELinux labels are still in the archive; the archive extracts back to an identical tree. `--sort=name` fixes the order of entries (otherwise that of the filesystem) and `--format=posix` is explicit instead of chosen by tar. Tests with the real tar: `RealTarTests` (a float `st_mtime` passed back to `os.utime` moves the nanoseconds of mtime and makes such a test fail by itself; use `ns=`).
- **Essential and optional parts.** A failure of `etc.tar`, `etc-diff.txt`, `image.json`, `kargs.txt`, the four account files or `subvolumes.json` aborts the capture (exit 1) and keeps the previous bundle. Missing optional parts are recorded as warnings in `manifest.json` and printed on stderr: flatpak lists, `fstab`, `crypttab`, DMI fields, Bluetooth addresses, a failed `lsattr`.
- **Which user.** `config.toml` `user`, else `SUDO_USER`; if neither names a non-root user in `/etc/passwd`, the capture stops with exit 3. The system timer must therefore run with `user` set in the config (written by `install`, M2).
- **Flatpak user list.** When capture runs as root it runs `runuser -u <user> -- env -u XDG_DATA_HOME -u XDG_CONFIG_HOME HOME=<home of the user> flatpak list --user ...`. The environment is set explicitly because flatpak finds the user installation through `HOME` and `XDG_DATA_HOME`, and a wrong `HOME` does not fail: the list comes back empty with exit status 0, so a restore would reinstall nothing and the bundle would still look complete. As a cross-check, an empty list next to application directories under `<home>/.local/share/flatpak/app` is a warning in `manifest.json`. (On the development machine the user has no user-installed applications, so the difference was not observed there; only that a wrong `HOME` is accepted with exit status 0.)
- **`product_uuid` is root-only** [host]; it is read as root and recorded as `null` with a warning otherwise. Bluetooth adapter addresses are the directory names under `/var/lib/bluetooth` (root-only, upper-cased, only names shaped like an address); `bluetoothctl list` is the fallback.

### E.2 Schemas (bundle format 1)

`manifest.json`:

```json
{"format": 1, "smartsnap_version": "0.1.0-m1", "created": "2026-11-15T10:00:00Z", "hostname": "…",
 "warnings": ["…"],
 "files": {"<name>": {"size": 123, "sha256": "…"}}}
```

`files` lists every other file of the bundle; the manifest itself is not listed. Restore verifies the hashes before use (D7).

`image.json` (booted deployment of `rpm-ostree status --json`):

```json
{"reference": "ostree-image-signed:docker://ghcr.io/ublue-os/bazzite-nvidia-open:stable",
 "digest": "sha256:…", "version": "44.20261012.1", "timestamp": 1791849998, "checksum": "…", "pinned": false,
 "layered_requested": [], "layered_installed": [], "local_packages": [],
 "overrides_replace": [], "overrides_remove": []}
```

`machine.json`:

```json
{"hostname": "…", "sys_vendor": "LENOVO", "board_name": "LNVNB161216", "product_name": "82B5",
 "product_uuid": null, "bluetooth_adapters": ["B4:0E:DE:96:17:65"],
 "user": {"name": "pedro", "uid": 1000, "gid": 1000, "home": "/home/pedro"}}
```

`subvolumes.json`: a list of nested subvolumes inside the configured subvolumes, sorted by subvolume and path; `path` is relative to the containing subvolume; `nocow` comes from `lsattr -d`; `uid`, `gid`, `mode` (integer) are those of the directory.

```json
[{"subvolume": "home", "path": "pedro/.cache", "id": 271, "nocow": false, "uid": 1000, "gid": 1000, "mode": 493}]
```

`image_name(reference)` strips the transport and tag (`ghcr.io/ublue-os/bazzite-nvidia-open`); step A2 compares these names.

### E.3 Configuration

- `config.toml` is read with `tomllib`, so reading it needs Python 3.11 or newer. The "Python 3.9" constraint of section 8 applies to `list` and `restore path`, which do not read the config.
- Unknown keys, in any table, are an error (exit 1). A missing file means defaults.
- **Validated when loaded** (`validate_config`, called by `config_from_dict`), so every command gets a checked configuration, and an invalid file stops any command with exit 1 before it does anything. Checked: the type of every key (taken from the field annotations; `true` is not accepted as a number), plain names for `snapshot_dir`, subvolumes and target names (not `.` or `..`), `pool` an absolute plain path without `.` or `..` components, `user` a user name, retention like `24h 14d 4w`, UUIDs, numbers not negative, target names unique, exclusion paths absolute. The renderers check again, because tests and `install` may build a `Config` in code. All problems are reported together.
- The TOML tables `[[target]]` and `[[exclude]]` map to `targets` and `excludes`.

### E.4 Command line

- `-v` and `--dry-run` are accepted before and after the command and subcommand; `--config PATH` only before. `capture` has a hidden `--bundle-dir DIR` for tests.
- Commands that are not implemented yet run their preflight (where section 2.3 requires it), print "not implemented yet (milestone Mx)" and exit 3.
- Each command has one of three profiles in `cli.py`, which says what `main` does before the handler runs: **reads** (preflight, config; `disk list`, `exclude list`, `check`, `status`, `space`), **changes** (preflight, config, the lock of E.10; `install`, `disk enroll`, `disk adopt`, `exclude add`, `capture`, `snapshot`, `send`, `restore system`), **portable** (none of these: `list`, `restore path`, which get `ctx.cfg = None`). Whether `restore path --from local` needs the pool path from the config is decided in M3. A command that needs another combination gets its own profile.
- The process itself is started in one method, `Runner._spawn`; it is the only one a test double replaces (E.15).
- The runner (`Runner.run`) takes an argument list only (a string is a `TypeError`), starts no shell, sets `LC_ALL=C`, gives no stdin to the child, and skips commands marked `mutating=True` in dry-run mode. A missing command and a timeout are reported as `Failure`.

### E.5 Preflight

Six checks, all reported on failure (not only the first): ostree system; root; top-level subvolumes found with `btrfs subvolume list <pool>` and `top level 5` (skipped, reported as failed, when not root); a btrfs fstab line with `subvol=<name>` for each configured subvolume; `findmnt -M <pool>` shows btrfs with `subvolid=5`; btrbk at least 0.32 (major.minor comparison).

### E.6 Tests and fixtures

- Run: `python3 -m unittest discover -s tests -v` (no root, standard library only). 98 tests at the end of M1, 238 after the exclusion safeguards, 264 after the code layout of E.10, 271 after the flatpak and exclusion fixes below, 334 with `install` (E.11), 396 with `notify` and `check` (E.13), 449 with `disk` (E.14), 460 after the test layout of E.15: parsers, runner, configuration, preflight, capture, bundle writing, command line, lock, layout and build.
- Recorded fixtures (real output, 2026-11-15): `rpm-ostree-status.json`, `rpm-ostree-kargs.txt`, `flatpak-*.txt`, `lsblk.json`, `findmnt-btrfs.json`, `fstab`, the four account files, `bluetoothctl-list.txt`. `btrfs-subvolume-list.txt` and `ostree-config-diff.txt` were recorded on 2026-11-15 as well (in the second, one Wi-Fi profile name is replaced by `HomeWifi`). Synthetic fixtures in the documented format: `lsattr-*.txt`, and `btrfs-subvolume-list-nested.txt` (a layout with nested subvolumes, used by the nested-subvolume tests; stays synthetic because the real layout has none). See `tests/fixtures/README.md`. The recorded fixtures contain real UUIDs and volume serials of the development machine: keep the repository private.
- Recorded by the user on 2026-11-15 and checked: a real `capture` run (15 files, 0 warnings), `config-diff` and `subvolume list`. A test bundle written under `/tmp` contains `/etc/shadow` and must be removed afterwards.

### E.7 Findings from the recorded `config-diff` (relevant to section 7.6)

Format: `<flag>` (`M`, `A`, `D`), four spaces, path relative to `/etc`; paths may contain spaces. **Directories are listed as entries in addition to the files inside them** (12 of the 103 `M`/`A` entries here, for example `A    systemd/system.control` followed by every file under it). Restore must act on file entries, or extract a directory once with its content, never both.

Of the 104 entries on the development machine (103 `M`/`A`, 1 `D`), 91 are files. The never-transfer list of 7.6 covers 12 of them. The remaining 79 fall into groups:

| Group | Examples | Restore? |
|---|---|---|
| Accounts, beyond 7.6 | `passwd-`, `shadow-`, `group-`, `gshadow-`, `subuid-`, `subgid-`, `.pwd.lock` | never (backup copies and lock of the files 7.6 already excludes) |
| Install- or machine-specific, beyond 7.6 | `adjtime`, `sysconfig/anaconda`, `.updated`, `.rpm-ostree-shadow-mode-fixed2.stamp`, `.fedora-kinoite-plasmalogin-workaround` | never |
| Generated by tools from other state | `selinux/targeted/**` (policy store), `udev/hwdb.bin`, `tuned/*`, `modprobe.d/tuned.conf`, `authselect/*`, `dconf/db/distro`, `cups/subscriptions.conf*`, `foomatic/hashes.d/*`, `firewalld/zones/FedoraWorkstation.xml*`, `audit/audit.rules`, `motd.d/boot-status`, `cardwire/**` | never; the tools regenerate them |
| Image bookkeeping | `bazzite/*` (`image_name`, `image_branch`, `fedora_version`, `hws_version`, `flatpak_manager_*`, `fixups`) | never: restoring them would misreport the installed image |
| Runtime state tied to numeric ids | `systemd/system.control/**`, including `user-967.slice.d` (a system user) next to `user-1000.slice.d` | never by default; written by `systemctl set-property` |
| User decisions | `NetworkManager/system-connections/*` (2 profiles), `btrbk/btrbk.conf`, `systemd/system/btrbk.{service,timer}` and the `timers.target.wants/btrbk.timer` symlink | restore |
| Installer choices, uncertain | `locale.conf`, `vconsole.conf`, `localtime`, `X11/xorg.conf.d/00-keyboard.conf` | ask in the plan |
| Deletion (`D`) | the `flatpak-add-fedora-repos.service` wants symlink | listed, not acted on (as 7.6 says) |

So roughly a dozen of the 91 files are decisions of the user. With the 7.6 list alone, a restore would offer 79 files, most of them generated, some of them harmful (`bazzite/image_name`, the SELinux policy store). The test `test_recorded` and this table are the evidence; Q13 records the decision taken on it (section 7.6).


### E.8 Generated files (M2, step 1)

Produced by `render_all` (`smartsnap`); the code is authoritative for the exact text, this section is the rendering with the default configuration and one enrolled disk. All values are validated before rendering (plain paths and names, retention of the form `24h 14d 4w`, UUIDs), so a value cannot add a line or an option. Checked with the real tools on 2026-11-15: `systemd-analyze verify` (no findings), `udevadm verify` (success), `btrbk -c <file> list config` (both configs parse, a bad option is rejected).

Details fixed while writing them:

- `snapshot_preserve_min` is a constant `2d`; `snapshot_preserve` is `retention.local`; the send config adds `incremental yes`, `target_preserve_min no` and `target_preserve` from `retention.target`. Both share the lock file and the log.
- All enrolled disks are mounted at the same path, so one send config serves every disk; targets are `<mount>/bazzite_<subvolume>`.
- The udev rule matches `ACTION=="add"` only (not `change`), so a stream of change events does not start repeated runs; `send` is idempotent and takes a lock anyway. The UUID is written in lower case, as udev reports it.
- `smartsnap-send.service` has no `[Install]` section and `TimeoutStartSec=infinity` (the first transfer is long). The units that take part in a backup run with `Nice=10` and idle I/O class.
- `OnFailure=smartsnap-notify@%n.service` is set on the three services but not on the notify unit itself. The notify unit calls a **hidden command `smartsnap notify --unit <unit>`**, which is not part of the contract of section 8 (it exists for the unit only) and is implemented with the notifications.
- `capture` writes nothing when every file of the bundle is identical to the one already there (sha256 list of the manifest; the timestamp and warnings are ignored; sizes on disk are checked). Without this, `etc.tar` (49 MiB) would be rewritten every hour as new extents, and `snapshot_create onchange` could never skip a snapshot. On a working desktop `home` and `var` change every hour by themselves (browser, journal), so `onchange` rarely skips a snapshot there; the saving is that 49 MiB per hour does not enter the history.

`/etc/smartsnap/btrbk-local.conf`:

```
# Generated by smartsnap. Do not edit: `smartsnap install` overwrites this file.
transaction_log         /var/log/btrbk.log
lockfile                /run/lock/btrbk.lock
timestamp_format        long
snapshot_create         onchange
snapshot_preserve_min   2d
snapshot_preserve       24h 14d 4w

volume /var/mnt/btr_pool
  snapshot_dir _btrbk_snap
  subvolume home
  subvolume var
```

`/etc/smartsnap/btrbk-send.conf`:

```
# Generated by smartsnap. Do not edit: `smartsnap install` overwrites this file.
transaction_log         /var/log/btrbk.log
lockfile                /run/lock/btrbk.lock
timestamp_format        long
snapshot_create         onchange
snapshot_preserve_min   2d
snapshot_preserve       24h 14d 4w
incremental             yes
target_preserve_min     no
target_preserve         14d 8w 6m

volume /var/mnt/btr_pool
  snapshot_dir _btrbk_snap
  subvolume home
    target /run/smartsnap/target/bazzite_home
  subvolume var
    target /run/smartsnap/target/bazzite_var
```

`/etc/udev/rules.d/90-smartsnap.rules`:

```
# Generated by smartsnap. Do not edit: `smartsnap install` overwrites this file.
# One rule per enrolled backup disk; plugging it in starts smartsnap-send.service.
# disk-a
ACTION=="add", SUBSYSTEM=="block", ENV{ID_FS_TYPE}=="crypto_LUKS", ENV{ID_FS_UUID}=="b9b80d18-072c-45b0-b7c7-df942d5f3c1b", TAG+="systemd", ENV{SYSTEMD_WANTS}+="smartsnap-send.service"
```

`/etc/systemd/system/smartsnap-snapshot.service`:

```
[Unit]
Description=smartsnap: capture system state and take local snapshots
OnFailure=smartsnap-notify@%n.service

[Service]
Type=oneshot
ExecStart=/usr/local/bin/smartsnap snapshot
Nice=10
IOSchedulingClass=idle
```

`/etc/systemd/system/smartsnap-snapshot.timer`:

```
[Unit]
Description=smartsnap: hourly snapshot

[Timer]
OnCalendar=hourly
Persistent=true
AccuracySec=1min

[Install]
WantedBy=timers.target
```

`/etc/systemd/system/smartsnap-send.service`:

```
[Unit]
Description=smartsnap: send snapshots to the backup disk
OnFailure=smartsnap-notify@%n.service

# No [Install] section: the udev rule starts this unit when an enrolled disk appears.
[Service]
Type=oneshot
ExecStart=/usr/local/bin/smartsnap send
TimeoutStartSec=infinity
Nice=10
IOSchedulingClass=idle
```

`/etc/systemd/system/smartsnap-check.service`:

```
[Unit]
Description=smartsnap: warn about stale backups and low space
OnFailure=smartsnap-notify@%n.service

[Service]
Type=oneshot
ExecStart=/usr/local/bin/smartsnap check
```

`/etc/systemd/system/smartsnap-check.timer`:

```
[Unit]
Description=smartsnap: daily check

[Timer]
OnCalendar=daily
Persistent=true
AccuracySec=10min

[Install]
WantedBy=timers.target
```

`/etc/systemd/system/smartsnap-notify@.service`:

```
[Unit]
Description=smartsnap: notify about the failure of %i

[Service]
Type=oneshot
ExecStart=/usr/local/bin/smartsnap notify --unit %i
```

### E.9 `exclude` (M2, step 2)

**Mechanics measured on the development machine, 2026-11-15** (kernel 7.2.9, btrfs-progs 7.1, `home` is a btrfs subvolume; done as the user in a scratch directory, then removed):

- `btrfs subvolume create` works without root. `btrfs subvolume list -o` does not ("Operation not permitted"), so `exclude` runs as root like every command that changes the system. `btrfs subvolume show` and `list -o` as root were not run by me **[test]**; the first real run by the user covers them.
- `cp -a -- SRC/. DST/` copies the attributes of the top directory itself (mode, ACL, SELinux context). This matters: a new subvolume starts as `unlabeled_t`.
- `mv -T --exchange DIR SUBVOL` swaps a plain directory and a subvolume (contents and inodes change places; the former directory becomes the subvolume, inode 256). **Without `-T` it fails** ("Unknown error -1"), because a directory destination is taken as a target directory. The same applies to B5 of 7.4; the spec now says `mv -T --exchange` everywhere.
- `chattr +C` on the empty new subvolume is inherited by files created in it afterwards.
- **Cloning into a no-CoW directory fails** (`cp --reflink=always`: "failed to clone ...: Invalid argument"): a no-CoW file cannot share extents with a CoW one. With `--nocow` the data is therefore copied for real (`--reflink=never`), which takes time and space (checked: `du -sb` against free space, factor 1.1), and the flag applies to files created afterwards.
- A full cycle (create, `cp -a --reflink=always`, compare, exchange, remove) on a tree with a fifo, a dangling symlink, a symlink to a directory, a hard link, an ACL, a user xattr, a sparse file and mode 600 files produced no differences in `compare_trees` and a correct result.

**Checks before anything is changed** (`plan_exclude`, read-only): the path exists, is a directory and not a symlink (a path through `/home` is resolved to `/var/home`); `findmnt -T` shows btrfs and a configured subvolume; it is not a mount point or the subvolume root; it is not already a subvolume (then the command records it in `config.toml` if it is not recorded, says so and exits 0; if `<path>.smartsnap-new` exists next to it as a plain directory, it warns that this is probably the old directory of a run that stopped after the exchange, and removes nothing); no ancestor below the mount is a nested subvolume; `btrfs subvolume list -o` finds no nested subvolumes inside (a failure of that command is an error, not "none found"); **no process has its working directory, executable or an open file inside it** (`/proc`: working directory, executable, open files and the mapped files of `maps`, so a program that loaded a library from it and closed the descriptor is found too), so Steam or a VM must be closed first; **no mount point at or below it** (`/proc/self/mountinfo`; if it cannot be read the answer is refusal, not "none"), because `cp -a` would walk into it and copy another file system into the new subvolume (the container storage under `/var/lib/containers` is such a case). Not detected: a bind mount of the directory in another mount namespace; `<path>.smartsnap-new` does not exist (if it is a subvolume, the error calls it the unfinished copy of an interrupted run and gives the `btrfs subvolume delete` command; if it is anything else, the error says it was not made by smartsnap).

**Steps**: check that `mv --help` lists `--exchange` (a feature check, not a version number; the commands that need the exchange ask for it, the general preflight does not); create `<path>.smartsnap-new` as a subvolume; `chattr +C` if `--nocow`; copy; **verify**; **check the directory for use again** (the copy of a large directory takes time and a program may have started using it; if so, nothing is exchanged and the message names the copy to remove); `mv -T --exchange`; check that the names now point to the subvolume and the plain directory; `sync -f`; record in `config.toml`; **compare the old directory with the new subvolume once more** (anything written between the verified copy and the exchange shows up as a difference; then the old directory is not removed, the message says where it is and that the exclusion is in effect and recorded; skipped with `--keep-old`, which removes nothing); remove the old directory (`rm -rf --one-file-system`), or with `--keep-old` rename it to `<path>.before-exclude.<timestamp>`. `--dry-run` runs the checks and prints these commands.

- **Verification compares the trees, not hashes**: names, types, sizes, mtimes of files and subdirectories, modes, owners, symlink targets, device numbers and all xattrs (which include the SELinux label). A reflink copy cannot differ in content, and a failed `cp` raises before this point. The time of the top directory and of symlinks is not compared (they are not copied faithfully). Any difference stops the run with exit 5; the original stays untouched and the unfinished copy is left in place for inspection. Nothing is deleted before the verification passed.
- **Hard links to names outside the directory** cannot survive: hard links do not cross subvolumes, so such a file becomes an independent copy. The plan counts them and the command prints a warning with the first names; it does not refuse.
- **No-CoW is checked on the result**: the flag on the new directory right after `chattr` (before any data is copied), `lsattr -R` on every regular file of the copy (a file without the flag stops the run before the exchange), and the flag on the final path after the exchange.
- The old directory is removed by default, as 5.7 says: while it exists in `home`, the content is still in every new snapshot and the exclusion would have no effect. Snapshots taken earlier keep the old content until they expire (5.8); the command says so and names the local retention.
- The entry is appended to `config.toml` (created if absent; `install` adds the missing top-level keys, see 5.2); a path is written as a JSON string, which is valid TOML for any name. The append goes through `edit_config` (E.10).
- **After the exchange** the exclusion is in effect and the old directory waits at `<path>.smartsnap-new`. If `sync` or the config edit fails there, the error says exactly that: the path is excluded but not recorded, where the old directory with the original data is, and to run `exclude add` again to record it. A comparison that fails because a file vanished or became unreadable is a verification error (exit 5) before the exchange, naming the copy to delete. `exclude list` shows the recorded entries and whether each is still a subvolume, and lists nested subvolumes that are not recorded.
- Tests (`test_exclude.py`): the btrfs commands are faked and `cp`, `mv -T --exchange`, `rm` and `sync` run for real on a temporary tree, so the swap and the removal are exercised as they are; failure paths (failed copy, differing copy, wrong exchange) check that nothing is exchanged or removed. What the fake cannot show is behaviour on btrfs itself: that is the probe above and the first real run.

**Safeguards of 5.7 (implemented in M2; the restore part waits for M5):**

- **Steam rule** (`steam_directory_reason`). `exclude add` prints a warning and asks for confirmation when the path is a `steamapps` directory, contains one, or contains a Steam installation, recognised by the file `steam.sh` (on the development machine `~/.local/share/Steam` exists with `steam.sh` and has no `steamapps` yet, so the marker is needed for the warning to appear before the first game). It therefore also fires for `~/.local/share` and `~`. It does not fire for `steamapps/common`, `steamapps/shadercache` or other directories below `steamapps`. The search is breadth-first, up to 4 levels below the path and 5000 directories; beyond that there is no warning (best effort, stated in the code). A symlinked `steamapps` counts.
- **Confirmation** (`confirm`): `--yes` answers yes; on a terminal the answer is read (`y` or `yes`); without a terminal and without `--yes` the answer is no, the command exits with 4 and changes nothing. In `--dry-run` the warning is printed and nothing is asked.
- **`check_exclusions`** returns one line per recorded exclusion that is missing or has become a plain directory again (a program deleted and recreated it), naming the path and the command that repairs it. It is wired into `smartsnap check` when `check` is implemented; `exclude list` shows the same state.
- **Not done yet:** `NOT-BACKED-UP.txt` in recreated subvolumes belongs to step B4 of the restore (M5); test T-exclude-guard is complete only then.

### E.10 Code layout (decided 2026-11-15, during M2)

The single file had reached 1600 lines with about a third of the commands written, 440 of them for `exclude` alone. It is now a package that is still delivered as one file.

- **Source and delivery.** `src/smartsnap/` is the source. `tools/build.py` packs the `.py` files into `build/smartsnap`, a zipapp (`#!/usr/bin/env python3` followed by a zip archive). That one file is what `install` copies to `/usr/local/bin/smartsnap` and what goes into `smartsnap/` on the backup disk. The build is reproducible: sorted entries with a fixed timestamp, so the same source gives the same bytes. No bytecode goes into the archive, and none is written when it runs. `./smartsnap` in the checkout is a development launcher that runs `src/` in place and writes no bytecode (under `sudo` that bytecode would be owned by root). Reading the delivered file without the tool: `unzip -l smartsnap`, `unzip -p smartsnap smartsnap/exclude.py`.
- **Modules and what each may use:**

  | Module | Content | Uses |
  |---|---|---|
  | `errors` | exit codes, exception classes | — |
  | `runner` | `Runner`, `CommandResult`, `tail` | errors |
  | `parsers` | parsers of command output and system files | errors |
  | `files` | `atomic_write`, `fsync_dir` | — |
  | `config` | `Config` and its tables, loading, validation, edits of `config.toml` | errors, files |
  | `context` | `Host` (file access with an injectable root), `Context`, `resolve_user` | errors, runner, config, parsers |
  | `lock` | the smartsnap lock | errors |
  | `ui` | `confirm` | — |
  | `preflight` | the checks of 2.3 | core |
  | `capture` | 5.4 | core |
  | `render` | generated files (E.8) | config |
  | `exclude` | 5.7 | core, preflight, ui |
  | `install` | 5.2, E.11 | core, preflight, render, ui |
  | `state` | `state.json` (E.12) | files |
  | `snapshot` | 5.5, E.12 | core, capture, render, state |
  | `notify` | 5.6, E.13 | core |
  | `check` | 5.6, E.13 | core, exclude, state |
  | `disk` | 5.2, E.14 | core, render, state |
  | `cli` | the parser, the command table, `main` | everything |

  "Core" is `errors`, `runner`, `parsers`, `files`, `config`, `context`. A command lives in its own module, which holds both the logic and its `cmd_*` handler (normal output is printed there). A module of one command may use another when the spec composes them (`snapshot` runs `capture`). A helper that two commands need moves into the core when the second one appears, not before (for example `is_subvolume`, now in `exclude`).
- **Portable part (D8).** `errors`, `runner` and `parsers` must not import anything else of the package; the future modules of `list` and `restore path` join this group. `test_architecture` checks the imports and that every module parses as Python 3.9.
- **Lock.** Commands of the "changes" profile (E.4) hold an `flock` on `/run/lock/smartsnap.lock` while they run, taken after the preflight and skipped in `--dry-run`. The file holds the pid and the command of the holder. A second such command does not wait: it exits 3 and names the one that is running. The kernel releases the lock when the process ends, so there is never a stale lock; child processes do not inherit it. btrbk keeps its own lock. **Decided with `snapshot` (E.12):** the scheduled `snapshot` waits for the lock up to 10 minutes (profile key `lock_wait`); every other command still refuses at once.
- **Edits of `config.toml`** go through `config.edit_config`. The file belongs to the person: smartsnap only appends tables (`[[exclude]]` now, the missing keys from `install` later), never rewrites existing text, and keeps comments and layout. Before writing, the result is parsed and validated; an edit that would make the file invalid is refused and the file stays as it was. The new text replaces the file atomically (temporary file in the same directory, `fsync`, `rename`, `fsync` of the directory; the mode of the old file is kept), so a timer that reads the config at the same moment sees the old or the new file, never half of it. `write_bundle` also syncs the directory after its renames.
- **Errors.** Commands raise the exceptions of `errors`; `main` is the one place that prints them and turns them into exit codes. An `OSError` that no command anticipated is printed as a one-line error with exit 1, and the traceback appears only with `-v`. A command that can stop between two states catches errors at those points itself and says what state the system is in and what to do (`exclude add` after the exchange is the first case; `restore system` will have many). The general form of that, steps with checks and resume markers for T-resume, is designed with `restore system` in M5, from the two examples that exist by then (`exclude add`, `disk enroll`), and not before.

### E.11 `install` (M2, step 3)

Module `install.py`. Profile `INSTALL` (E.4): preflight without the btrbk check (`preflight.CHECKS` names the checks, a profile may skip some, nothing else may), configuration, lock. The command computes a plan without changing anything and prints it; `--dry-run` stops there. Applying the plan is idempotent: a file that already has the intended bytes and mode is left alone, so an interrupted run is finished by running the command again (checked by a test that writes one file and repeats).

**Programs.** The tool installed is the running single file, found as the zip archive `argv[0]` points to. Started from the sources the command refuses ("build it and run that: `python3 tools/build.py && sudo build/smartsnap install`"); in `--dry-run` that is a warning, so the plan can still be seen. `btrbk` is copied from the file of that name next to the tool; without one, an existing btrbk of at least 0.32 is kept; without either, the command stops before writing anything. After writing, the installed `smartsnap --version` and `btrbk --version` must run.

**Configuration.** `config.plan_missing_keys` computes the new text of `config.toml`; `add_missing_keys` is the same with the write. Keys: `pool`, `snapshot_dir`, `subvolumes`, `user`, those the file lacks. `user` is `user` of the file, else the user who ran sudo, which must be in `/etc/passwd`; neither is an error. A new file gets the keys and a commented template of the optional tables; an existing one gets the keys inserted before its first table, and nothing else changes. The edit is checked before it is written: the result parses; every old key has its old value; every added key is top-level with the intended value; the whole passes the validation of the configuration. A line that only looks like a table header (inside a multi-line string) fails that check and the edit is refused (test).

**Generated files.** `render_all` (E.8), mode 0644, each compared with what is there. After a change of a unit or of the udev rule: `systemctl daemon-reload` and `udevadm control --reload`.

**Old schedule.** `systemctl is-enabled btrbk.timer`; when it is enabled the plan says so and applying asks (`--yes` answers; without a terminal and without `--yes` the answer is no and a warning says the old timer keeps running). Its unit files and `/etc/btrbk/btrbk.conf` are never touched.

**Large files.** Files whose allocated size is 1 GiB or more in the configured subvolumes, found by walking `<pool>/<subvolume>` (a view without the bind mounts of the running system). A directory with another device number is a nested subvolume and is skipped, as it is outside the snapshots. Sparse files count by what they occupy (`st_blocks`). The paths are shown as the user knows them (the mount point of the subvolume from fstab). Ten are listed, largest first. Measured on the development machine as a normal user: 6 s, one file (the 8.4 GiB ISO). With `--enable-timers` and large files present, enabling asks first.

**Warnings only (never fixed by the command):** the pool's fstab line missing, or naming another UUID than the file system there (the LUKS UUID is the usual mistake); no `compress` option on the pool mount (Q9); a snapper configuration for the home directory.

**Timers.** All are written; none is enabled by default. `--enable-timers` enables those whose command exists (`READY_TIMERS`: `smartsnap-snapshot.timer` since `snapshot` was implemented; `smartsnap-check.timer` joins when `check` is), because a timer that runs a missing command only fails and notifies. **Gap warning:** when the run disabled the old `btrbk.timer` and enabled no new one, it says in so many words that nothing takes snapshots now and how to change that (found on the first real run on the development machine, where this was the actual state after "done").

**Code moves.** `resolve_user` moved from `capture` to `context` because `install` needs it too (E.10: a helper moves into the core when a second command needs it).

**Tests.** `test_install.py` works in a temporary root: the host root of the context maps every path the command writes, systemd and udev commands are faked, and a helper refuses to write outside the root (an early version of the test helper did not, and tried to write to the real `/etc`; it failed only for lack of permission). The skipping of nested subvolumes needs a second device number, which a temporary directory cannot give; that test substitutes the entries, and the real behaviour is checked in the first run on the host.

### E.12 `snapshot`, `state.json`, waiting for the lock (M2, step 4)

**`snapshot`** (module `snapshot.py`, profile `SNAPSHOT` = "changes" plus `lock_wait`): `capture` (the shared `capture.capture_bundle`; an unchanged bundle is not rewritten, E.1), then `btrbk -c /etc/smartsnap/btrbk-local.conf run`. In `--dry-run` the bundle is collected but not written and btrbk is asked for `dryrun` ("don't run btrfs commands; show what would be executed", btrbk 0.32.7 help) as a read-only command. Without the generated configuration (`install` not run) the command stops with exit 3 before running anything. What btrbk printed is shown; capture warnings go to stderr. Any failure of capture or btrbk is reported (exit 1) and recorded; a failure to record it never hides the real error.

**btrbk commands (from its help, relevant to `send`):** `run` = snapshot and backup operations; `snapshot` = snapshots only; `resume` = "run backup operations, **and delete snapshots**". `resume` therefore applies the retention of the configuration it is given to the local snapshots as well. This is why both generated configs carry the same `snapshot_preserve` (5.3): `send` must not shorten or lengthen the local history.

**`state.json`** (module `state.py`): `{"version": 1, "local": {...}, "targets": {"<luks-uuid>": {...}}}`, written atomically by the commands that hold the lock (one writer), `0644`. A missing file is an empty state; a damaged one (not JSON, wrong version, wrong shape) is moved to `state.json.damaged` and a new one is started, with a warning: the state must never stop a backup. `local` after `snapshot`: `last_attempt` (UTC), `last_ok`, `last_error`, `last_success` (kept when a later run fails), `bundle` (`written` or `unchanged`), `warnings` (count), `pool_used_bytes`, `pool_free_bytes` (from `statvfs`, approximate on btrfs). The per-disk entries are written by `send` (5.6).

**Waiting for the lock (decides the open item of E.10).** The scheduled `snapshot` waits for the lock for up to 600 seconds (retrying every 2 s, never sleeping longer than what is left), then exits 3 naming the holder and saying how long it waited. Reason: an `exclude add` of a large directory, or a manual `capture`, takes minutes, and an hourly snapshot that fails and notifies about something expected teaches the person to ignore notifications. A snapshot taken in the middle of an exclusion would be wrong, so it must not run, only wait. Every other command that changes the system still refuses at once (the person is there and can retry). The option is the profile key `lock_wait` (E.4); `lock.exclusive(path, what, wait)` takes injectable `_sleep` and `_clock` for the tests.

**Tests** (`test_snapshot.py`, 22 new): order (capture before btrbk), the btrbk command and its `mutating` flag, what is recorded, an unchanged bundle, failures of capture and of btrbk (and that the last success survives), dry run (no bundle, no state, `dryrun` not marked mutating), a failure to record, the profile, the state file (damaged, wrong version, atomic, other entries kept), and the lock waiting with a fake clock.

### E.13 `notify` and `check` (M2, step 5)

**`notify --unit U`** (module `notify.py`, hidden). Started by `OnFailure=smartsnap-notify@%n.service` (E.8). It prints a title (`smartsnap: <unit> failed`) and the last lines of the unit's log (`journalctl -u U -n 12 --no-pager -o cat`, the last 6 lines, at most 600 characters; without log lines a pointer to the `journalctl` command) to the journal, then hands the same to the desktop. It always exits 0: a failed notification must not fail the unit in turn. The unit name is checked (`[A-Za-z0-9_.@:-]+`). **Profile `NOTIFY`: no preflight, no lock, no configuration loaded in advance.** It is what tells the person that something failed, so it must not depend on anything that may be the failure (a broken layout, a damaged config). It reads the configuration itself; a missing or invalid one costs the desktop notification and only that.

**Delivery** (`notify_user`, shared with later commands such as `send`): through the session bus of the configured user, `runuser -u <user> -- env DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/<uid>/bus notify-send --app-name=smartsnap --urgency=<u> -- <title> <body>`. The `--` makes text that looks like an option stay text. No session (`/run/user/<uid>/bus` missing), an unknown user, a missing tool or a refusal are logged and mean "not delivered", never an error. Whether `runuser` and the bus work from a root process under SELinux was **T-notify [test]**: the unit tests use a fake runner, so it was checked on the host by running `sudo smartsnap notify --unit smartsnap-snapshot.service`; **confirmed 2026-11-15, the notification appeared on the desktop** (run from a root shell via sudo; from a system service started by systemd it is confirmed once an `OnFailure=` actually fires).

**`check`** (module `check.py`, profile "reads", daily timer). Problems it reports, each as one sentence:

| Problem | Source |
|---|---|
| no successful local snapshot recorded, or the last one is older than a day | `state.json` `local.last_success` |
| the last snapshot attempt failed (with the reason) | `local.last_ok`, `local.last_error` |
| `smartsnap-snapshot.timer` is not enabled (nothing takes snapshots; the state after `install` disabled the old timer) | `systemctl is-enabled` |
| free space on the pool below `min_free_local_gib` | live `statvfs` |
| no backup disk enrolled (the snapshots exist only on this machine) | configuration |
| per enrolled disk: never backed up; last backup older than `max_backup_age_days`; fewer than `min_free_target_gib` free after the last backup | `targets.<luks-uuid>.last_success`, `.free_bytes` |
| a recorded exclusion that is missing or a plain directory again | `exclude.check_exclusions` |

**Decision: `check` exits 1 when it finds anything.** The unit then fails and `OnFailure=` starts `notify`, whose text is the last lines of the check's own output, that is, the sentences above. No separate notification path exists for `check`. The cost is that a standing problem (for example the missing disk) is reported every day; that is the intended reminder, and each problem line says what to do. Each disk is judged by its own entry in `state.json` (5.6): a fresh backup on one disk does not hide a stale one in the cabinet (test).

**On the first live run** (development machine, as a normal user, read-only) `check` reported exactly one problem: no backup disk enrolled.

**argparse note.** `add_parser(name, help=argparse.SUPPRESS)` does not hide a subcommand; Python 3.14 lists it as `==SUPPRESS==`. A hidden command is added without any `help` argument (`command(..., help=None)` in `cli.py`); a test checks that `notify` is absent from `--help`. `pool_usage` moved from `snapshot` to `context` (used by `snapshot` and `check`).

### E.14 `disk enroll` and `disk list` (M2, step 6)

Module `disk.py`. `enroll` is the only command that formats anything (D6). Profile "changes". Two halves: a plan made without touching the disk, and, after the confirmation, the execution.

**Plan (`plan_enroll`, read-only; this is all that `--dry-run` runs).** `lsblk -J -b` on the device (a failure there means "not a block device"). Refused, all reasons listed together: anything on it is mounted; it is open as an encrypted device; it is, or is part of, what the running system stands on (the sources of the pool, `/`, `/boot` and `/var`, followed down through `lsblk -s` to their disks); it is already an enrolled disk (by LUKS UUID); the name is already used. The output shows the device, its size and model, what is on it (every partition with type, size, filesystem, label, UUID), the commands that will run, and that all of it will be destroyed. **Deviation from 5.2:** "used space" is not shown; an unmounted filesystem has none to read without mounting it, and the command never mounts what it has not made.

**Confirmation.** The person types the phrase `<size> <model>` (for example `931.5 GiB WDC WD10EZEX-00`; the model is the disk's, taken from the ancestors of a partition; a loop device has none and needs the size only). Any other input, none at all, or end of input is a refusal (exit 4, nothing changed). There is no `--yes` and no option that answers for the person (a test checks that the parser rejects it). Piping the phrase on stdin works: that is typing it.

**Passphrase.** Asked twice on a terminal, or read from `--passphrase-file` (for tests and scripts): the file must not be readable by group or others, a single trailing newline is dropped. At least 8 characters. It is asked **after** the confirmation and before anything is changed. It reaches cryptsetup only through stdin (`--key-file=-`), never in a command line (test: no argv contains it).

**Execution** (`execute_enroll`), each step checked, cleanup in `finally`:

1. `cryptsetup luksFormat --type luks2 --label smartsnap-backup --batch-mode --key-file=- <device>` (passphrase on stdin). Slot 0.
2. `cryptsetup luksUUID`; the name is `--name` or `disk-` and the first 8 characters of this UUID (known only now).
3. A key file of 64 random bytes: `/etc/smartsnap/keys/<luks-uuid>.key`, mode 0400 in a 0700 directory, written atomically. `cryptsetup luksAddKey --key-file=- <device> <keyfile>`: slot 1.
4. `cryptsetup open --key-file <keyfile> <device> smartsnap-enroll`: opened with the key file, so slot 1 is proved to work. A mapping of that name that already exists stops the command before formatting.
5. `mkfs.btrfs -q -L smartsnap-backup /dev/mapper/smartsnap-enroll`; mounted at `/run/smartsnap/enroll` with `compress=zstd:3,noatime`.
6. On it: `smartsnap/`, `bazzite_home/`, `bazzite_var/`, the marker `.smartsnap-target` (JSON: `format`, `tool`, `target_id` = `luks_uuid`, `btrfs_uuid`, `name`, `hostname`, `created`) and `README.txt` (how to open and read the disk without the tool).
7. `[[target]]` appended to `config.toml` through `config.edit_config` (validated, atomic); the udev rule written again from the new configuration; `udevadm control --reload`.
8. Always: `umount`, then `cryptsetup close`, only what was mounted or opened. A cleanup that fails is logged and never hides the real error.

**What a failure says.** Every failure after the first change adds `State: ...` to the message: after `luksFormat`, that the disk is a LUKS container, not set up (with the key file path once it exists); after the layout, the exact `[[target]]` block to add to `config.toml` by hand; after the configuration was written, that the disk is recorded and `smartsnap install` writes the missing udev rule. A failure before the first change has no `State:` line, because nothing happened (test). `disk adopt` (a new system recognising a formatted disk) is still a stub; the instructions do not depend on it.

**Closing summary** tells the person to store a copy of the LUKS header off the machine (`luksHeaderBackup`), that the key file is lost with this machine's disk and the passphrase is what opens the backup disk on a new system, and that plugging the disk in again (or `smartsnap send`) makes the first backup.

**`disk list`** (profile "reads"): each enrolled disk with its LUKS UUID, whether a block device with that UUID is connected (and as what), the last successful backup and the free space after it (both from `state.json`, by the disk's own entry).

**Tests:** `test_disk.py` (53): the plan and every refusal, the dry run, the confirmation, the passphrase, the order and shape of every command, where the secret goes, the key file, the layout and marker, the configuration and rule, cleanup order, each failure stage. The fake runner now reports the end of stderr in the error of a failed command, as the real one does (three tests had not been seeing the text of the failure). **Not covered by unit tests, checked by `tools/loop-test.sh`** (`sudo tools/loop-test.sh`, a throw-away loop device, no real disk): that cryptsetup, mkfs.btrfs and mount accept these arguments; the two key slots; that both the passphrase and the key file open the disk; the label; the marker on the real filesystem; that the device is left closed and unmounted; the refusal to enroll the same disk twice. Status: written, **not yet run on the host**.

### E.15 Test layout (decided 2026-11-16)

The unit tests of level 1 (9.1) had grown to 449 with four private copies of "a temporary system", three fake terminals and two fake runners, one of which did not behave like the real runner in a dry run. The rules below are what keeps the tests cheap to maintain; `tests/helpers.py` holds everything they share, and `test_architecture.py` enforces the rules that can be checked.

**Where the expected value comes from.** A test never computes what it expects with the code it tests. The expected value comes from one of three places:

| Source | Used for | Where |
|---|---|---|
| This spec | the command line of section 8 (commands, arguments, options, exit codes), the text of every generated file (E.8), which module may import which (table of E.10) | `test_spec.py`, `test_architecture.py`; they read the spec itself (`helpers.spec_section`, `helpers.code_blocks`) |
| Recordings of the real system | everything a parser reads | `tests/fixtures/` (E.6) |
| Written out in the test | behaviour: what was run, what is on disk, the exit code, the state | the test of the module |

A test of the first kind that fails means the code and the spec disagree; one of the two is changed, on purpose. Section 8 and E.8 are therefore always current: an option added to the parser without the spec fails `test_spec` (the first run found `install --enable-timers --yes`, `disk enroll --name --passphrase-file` and the `preflight` import of `exclude` missing from the spec). The code blocks of E.8 are compared byte for byte, so they are edited only together with `render.py`.

**Test doubles replace boundaries, not parts of the program.** The program touches the outside world in four places, each already a parameter of `Context` or one function, and each has exactly one double:

| Boundary | In the program | In the tests |
|---|---|---|
| Processes | `Runner._spawn` | `helpers.FakeRunner` (answers from rules; `missing=` for a program that is not installed) and `ExcludeRunner` in `test_exclude.py` (runs `cp`, `mv`, `rm` for real). Both inherit `Runner` and replace `_spawn` only, so the argument check, dry-run and the error text are the real code |
| Files of the system | `Host(root)` | `helpers.World`: a temporary directory as the root; paths are given as the program knows them, and nothing can be written outside it |
| Clock | `Context.now` | `helpers.FIXED_NOW` |
| Terminal | `sys.stdin`, `print` | `helpers.FakeStdin`, `helpers.call` (runs a handler as `main` does and returns the exit code or the error, stdout and stderr) |

A new fake runner that does not inherit `Runner`, or overrides `run` with its own argument list, fails `test_architecture`. Inside the program `mock.patch` is used only where no boundary exists yet (a constant such as `LARGE_FILE_BYTES`, `statvfs` in `pool_usage`); when a second test needs the same patch, the thing becomes a parameter.

**Tests are silent.** `helpers.TestCase`, the base of every test class, fails a test that lets anything through to stdout or stderr. What the code prints or logs is captured and checked (`helpers.call`, `assertLogs`). Introducing this found six tests in which a warning required by the spec (a damaged `state.json`, a notification that could not be delivered, a failed cleanup) was printed and never checked, and passed or not depending on the order of the tests.

**One test file per module.** The tests of `disk.py` are in `test_disk.py`. Every module except `errors`, `__init__` and `__main__` has its file (checked). `test_spec.py` and `test_architecture.py` are the two files that belong to no module.

**What a test asserts, in this order of preference:** the commands that were asked for and their `mutating` flag; the files and their modes; the exit code or the class of the error; the recorded state. The wording of a message is asserted only when the wording is the instruction to the person (a `State:` line, a command to run, the phrase to type). A test reaches a module through its plan function and its `cmd_*` handler, not through its private helpers.

**Safety properties are written out literally and stay that way,** even where the same value could be read from the code, because a change of code and test together would remove the protection unnoticed: the passphrase never appears in a command line; `disk enroll` has no option that answers the confirmation; `etc.tar` excludes the keys; nothing is removed before the verification passed; a dry run asks for no mutating command.

**Levels.** Level 1 never needs root and starts no program that changes the system; real programs are run only on a temporary tree (`tar`, `cp`, `mv`, `rm`, the built zipapp). What needs root or btrfs is a script run by the user (`tools/loop-test.sh`) until the VM of M4 exists, and is listed in the section of its command as "not covered by unit tests".

**Static checks** are development tools, not dependencies: the delivered file stays standard library only, and nothing is installed on the host outside a virtual environment in the home directory (`~/.venvs/smartsnap-dev`, with `ruff` and `mypy`). `ruff check` is configured in `pyproject.toml` with the rules for mistakes only (pyflakes, pycodestyle, bugbear) and passes. `mypy` is not configured yet: its first run (2026-11-16, `--python-version 3.10 --check-untyped-defs src/smartsnap`) reported 51 findings, nearly all of one cause, `Context.cfg` being `Optional` for the portable commands while every other command uses it without a check; that is decided together with the first portable command in M3. Without the virtual environment, `python3 -X dev -W error::ResourceWarning -m unittest discover -s tests` is the strictest run available.
