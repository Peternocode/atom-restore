## 5. Backup

### 5.1 Configuration

`/etc/smartsnap/config.toml`:

```toml
pool = "/var/mnt/btr_pool"
snapshot_dir = "_btrbk_snap"
subvolumes = ["home", "var"]
user = "pedro"                      # receives notifications; owner check on restore

[mirror]                            # D9, section 5.3
target_keep = "1d"                  # the disk also keeps the first backup of today and of yesterday; "latest": newest only
send_every  = "daily"               # the timer that finds a connected disk (5.5); a systemd OnCalendar value

[check]
max_backup_age_days = 7
min_free_local_gib  = 30
min_free_target_gib = 30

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
3. Write `config.toml` if absent. If it exists (`exclude add` creates it with a single entry), add the keys that are missing, for example `user` taken from `SUDO_USER`, by inserting them before the first table header: a top-level key placed after a table would belong to that table. Existing values, comments and tables are never changed, and an existing file is never taken for a complete one. Generate the btrbk config, install and enable the units.
4. Warn if snapper has a config for `/var/home`, and if compression is not active.
5. If the earlier `btrbk.timer` is enabled, say so and ask before `systemctl disable --now btrbk.timer`; its unit files and `/etc/btrbk/btrbk.conf` are left as they are. Two schedules must not run at once.
6. List files larger than 1 GiB inside the configured subvolumes, largest first (on the development machine: the 8.6 GiB ISO, appendix A #5), and suggest `exclude add`. The send timer is enabled only after the user confirms; `exclude add` is therefore implemented before `install` enables anything. `install` writes the timers but enables only on `--enable-timers`, and only those whose command is implemented (E.11; both are, since E.13).

`disk enroll <device>`:

1. Print what is on the device: partitions, filesystems, labels, used space. Refuse if anything on it is mounted.
2. Require the user to type the device's size and model to confirm. There is no `--yes` for this step.
3. Create LUKS2; slot 0 is a passphrase entered twice; slot 1 is a generated key file stored under `/etc/smartsnap/keys/`.
4. Create btrfs, the directory layout of section 4.2, the marker and README.
5. Add a `[[target]]` entry, install the udev rule, reload udev.
6. Print a reminder to store a LUKS header backup of both disks off-machine.

A disk that was never enrolled is ignored, whatever it contains.

### 5.3 btrbk configuration

One generated file, `btrbk.conf`, used only by `send` (5.5), with the disk mounted. Two sections per subvolume: the **mirror** (`home.<ts>`, `var.<ts>`) and the **savepoints** (`home-savepoint.<ts>`, `var-savepoint.<ts>`, 5.9).

```
transaction_log         /var/log/btrbk.log
lockfile                /run/lock/btrbk.lock
timestamp_format        long
incremental             yes

volume /var/mnt/btr_pool
  snapshot_dir _btrbk_snap

  group mirror
  snapshot_create         always
  snapshot_preserve_min   latest
  snapshot_preserve       no
  target_preserve_min     latest
  target_preserve         1d
  subvolume home
    target /run/smartsnap/target/bazzite_home
  subvolume var
    target /run/smartsnap/target/bazzite_var

  group savepoint
  snapshot_preserve_min   all
  target_preserve_min     all
  subvolume home
    snapshot_name home-savepoint
    target /run/smartsnap/target/bazzite_home
  subvolume var
    snapshot_name var-savepoint
    target /run/smartsnap/target/bazzite_var
```

The exact placement of the options (global, volume or subvolume context, and whether `group` belongs on each subvolume) is fixed when the file is generated and checked with `btrbk -c … config print`; the text above states what each part must do (E.8).

What each side keeps:

- **The SSD keeps one mirror snapshot per subvolume**, the newest, which is also the last one sent: btrbk deletes the older ones after the transfer, and it never deletes the latest snapshot common to source and target (3.4). Its extra cost is what has changed since the last send. Because snapshots are taken only with the disk present, nothing accumulates while the disk is away, and the incremental chain never breaks: the parent is always on both sides.
- **The disk keeps the newest mirror snapshot and the first send of each day of the `target_keep` window.** btrbk's `Nd` keeps the first snapshot of today **and** of the N days before it, N+1 days in all (seen in `btrbk -n -S` on the host, 2026-11-20: `2d` kept the first of the 18th, 19th and 20th). The default `1d` therefore keeps the first send of today and of yesterday besides the newest, so a mistake noticed the next day can still be undone; a later send on the same day replaces the newest, not the first. After a longer absence only the newest remains, because btrbk counts days, not sends. The first version of D9 said `2d` for "today and yesterday", which was one day too many. `target_keep = "latest"` renders `target_preserve no` and keeps one copy.
- **Savepoints are kept on both sides until the user removes them** (`*_preserve_min all`; 5.9).

Before D9 there were two files, `btrbk-local.conf` for hourly snapshots and `btrbk-send.conf` for the transfer, because btrbk skips local cleanup when the target is absent (3.4); with a snapshot only at send time that case does not arise. The lesson of the first real `send` is kept: `target_preserve_min latest` makes every send end with the newest state on the disk (Appendix B).

Open detail: btrbk 0.32.7 has `send_compressed_data`; whether to enable it instead of recompressing on the target is decided after reading `btrbk.conf(5)` and measuring in the VM.

### 5.4 Capture bundle

`smartsnap capture` runs immediately before each snapshot (the mirror snapshot of `send` and every savepoint) and rewrites `/var/home/.smartsnap/capture/`:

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
| `smartsnap-send.service` | udev: `ENV{ID_FS_TYPE}=="crypto_LUKS", ENV{ID_FS_UUID}=="<uuid>"` sets `SYSTEMD_WANTS`; and the timer below | `smartsnap send --if-connected` |
| `smartsnap-send.timer` | `send_every` (default daily), `Persistent=true` | starts `smartsnap-send.service`; `--if-connected` exits 0 without a word when no enrolled disk is connected; a disk that stays plugged in and has spun down is woken by the first read |
| `smartsnap-check.timer` | daily | `smartsnap check` |
| `smartsnap-notify@.service` | `OnFailure=` of `smartsnap-send.service` and `smartsnap-check.service` | notification with the failed unit's last log lines |

`smartsnap send`, in one process with cleanup in `finally`:

1. Take the lock; find the enrolled device by UUID.
2. `cryptsetup open --key-file`; mount at `/run/smartsnap/target` with `compress=zstd:3,noatime`.
3. Verify the marker file matches the enrolled target; abort if not.
4. `btrbk clean` (remove incomplete backups from an interrupted run); `capture`; `btrbk run mirror` (snapshot, transfer, cleanup on both sides); `btrbk resume savepoint` (send the savepoints the disk lacks, create nothing).
5. Refresh `smartsnap/` on the disk; write the result to `state.json`.
6. Unmount, `cryptsetup close`, notify ("safe to unplug" or the error).

Unlocking and mounting inside the tool, rather than through crypttab and mount units, keeps the whole sequence in one testable place. **[test T-plug]**

Two details differ from the list above, for reasons in E.16: the disk is mounted read-only until the marker has been checked, and `send` notifies only success, because a failed `send` fails its unit and `OnFailure=` notifies the error.

### 5.6 Notifications and monitoring

- Every result is logged to the journal and recorded in `state.json`; `smartsnap status` shows it. Desktop notifications are best effort on top of that.
- Delivery from a root service: `runuser -u <user> -- env DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/<uid>/bus notify-send …`; skipped silently when the user has no session. **[test T-notify]** (SELinux may interfere.)
- `smartsnap check` warns when: the newest backup **on any enrolled disk** is older than `max_backup_age_days` (each disk is judged by its own last success and named in the message); free space on the pool or, from the last recorded value, on a disk is below the threshold. (The warning about the hourly timer went with that timer, D9.)
- **State is kept per disk.** `state.json` has a `local` entry (last snapshot, pool usage) and `targets.<luks-uuid>` entries (name, last attempt, last success, snapshots sent, used and free bytes after the last send, the savepoints on the disk and those to remove from it); the savepoint labels are in their own file (5.9). `check` and `status` read a disk's figures only from its own entry. With two disks used in turn, the one in the cabinet is judged by its own last success, not by the other's; an enrolled disk without an entry is reported as "never backed up", not skipped.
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
- Anything not excluded in advance goes to the disk with the next send and costs space there, not history: it leaves the disk within `target_keep` days of being deleted.

### 5.8 Retained data ("ballast")

A snapshot costs only what changed since the previous one, but whatever is deleted or overwritten stays allocated until the last snapshot that holds it is gone. Under D9 that bounds the retained data on each side without any budget:

| Where | Held besides the live data | Gone when |
|---|---|---|
| SSD | what changed since the last send | the next send |
| Disk | what changed during the last `target_keep` days | `target_keep` days later |
| Both | what the savepoints hold | the user removes the savepoint (5.9) |

So deleting a file frees its space on the SSD at the next send and on the disk within `target_keep` days, unless a savepoint holds it. `savepoint remove` shows how much a savepoint holds before it is removed (5.9). `check` keeps its free-space thresholds (5.6). Two traps stay real and are named in the user documentation: files rewritten in place (VM images, databases) make the SSD side as large as one day of their writes, and a savepoint kept for months holds everything deleted since it was taken.

Not done, as before: quota-based pruning, editing snapshots (a send parent must stay identical to its copy), deduplication, defragmentation (it breaks sharing with snapshots). Before D9 this section defined a change-rate budget with `find-new` measurement (Q12, T-ballast); a mirror has no long tail for it to watch, so it was dropped.

### 5.9 Savepoints

A savepoint is a snapshot the user asks for, kept until the user removes it: the only history under D9.

- `smartsnap savepoint create [<label>]`: `capture`, then `btrbk --preserve snapshot savepoint` (both `home` and `var`, one timestamp; `--preserve` keeps btrbk from reading the targets, which are not mounted, E.18). Works with the disk absent; the next `send` copies it to every enrolled disk it is connected to. The label goes into `/var/lib/smartsnap/savepoints.json` and, with each `send`, into `smartsnap/savepoints.json` on the disk, never into the name (btrbk names are `<snapshot_name>.<timestamp>`; E.18).
- `smartsnap savepoint list`: the savepoints on the SSD and, from the last send, on each disk, with label. The space one holds is shown by `remove` (measuring it walks every file, E.18).
- `smartsnap list` and `restore path` see savepoints like any snapshot and mark them (6); `--date` chooses among mirror snapshots and savepoints alike.
- `smartsnap savepoint remove <name>` (decided 2026-11-20, Q19), the one command that deletes a subvolume (section 8). `<name>` is the timestamp shown by `savepoint list`; it covers the `home` and `var` savepoint of that moment. The command shows the label, the date and the space the removal frees on the SSD (`btrfs filesystem du -s`, exclusive part; no quotas), then asks for `yes` (no `--yes`). It deletes the SSD copies with `btrfs subvolume delete` and records the name in `state.json` for every enrolled disk; the next `send` to a disk deletes its copies there, after the marker check. When a disk is connected, the command says so and gives `smartsnap send` to do that at once (decided in M3.5, E.18). A savepoint that is the only common parent of a transfer is still removable: the next mirror send takes the mirror snapshot as parent.

The mirror's own retention never touches a savepoint, because each section prunes only its own `snapshot_name` (3.4). **[test T-savepoint]**

---|---|---|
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

