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
target_preserve_min     latest
target_preserve         14d 8w 6m

  subvolume home
    target /run/smartsnap/target/bazzite_home
  subvolume var
    target /run/smartsnap/target/bazzite_var
```

What the target keeps: `target_preserve 14d 8w 6m` keeps the **first** snapshot of every day, week and month, and `resume` sends only the snapshots that this schedule would keep. With `target_preserve_min no` (the first version of this spec) a disk plugged in at 18:00 received the snapshot of 00:01 and not the newest one: found on the first real `send` (E.16), where the snapshots of 01:11 and 01:23 were left out because the day already had its first. `target_preserve_min latest` also keeps the newest backup, so every `send` ends with the disk holding the latest state; the one that was newest before is removed by the retention when a newer arrives, unless it is the first of its day.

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

Two details differ from the list above, for reasons in E.16: the disk is mounted read-only until the marker has been checked, and `send` notifies only success, because a failed `send` fails its unit and `OnFailure=` notifies the error.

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

