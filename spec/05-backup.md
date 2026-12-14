## 5. Backup

### 5.1 Configuration

`/etc/atom-restore/config.json` (ADR-0083): the program's file, not edited by hand. Commands write it through the model
of `config`, each after validating the whole (E.3): `install` (the user, from `SUDO_USER`, when the file names none),
`disk enroll` and `disk adopt` (a disk), `disk remove` (its entry), `exclude add` (an exclusion), `config set` (a value
of `mirror` or `check`). It is written whole, keys sorted (4.3, `store`), with every key and its value or default:

```json
{
  "blackbox": {"volume": "off"},
  "check": {"max_backup_age_days": 7, "min_free_local_gib": 30, "min_free_target_gib": 30},
  "exclude": [{"nocow": false, "path": "/var/home/pedro/.local/share/Steam/steamapps/common"}],
  "format": 1,
  "mirror": {"send_every": "daily", "target_keep": "1d"},
  "pool": "/var/mnt/btr_pool",
  "snapshot_dir": "_btrbk_snap",
  "subvolumes": ["home", "var"],
  "target": [{"btrfs_uuid": "…", "luks_uuid": "…", "name": "disk-a"}],
  "user": "pedro"
}
```

- `user` receives the notifications and owns the data checked on a restore.
- `mirror` (D9, 5.3): `target_keep`, what the disk keeps besides the newest snapshot (`"1d"`: the first backup of
  today and of yesterday; `"latest"`: the newest only); `send_every`, the systemd `OnCalendar` value of the timer that
  finds a connected disk (5.5).
- `blackbox` (ADR-0117, ADR-0126, ADR-0128, 7.2): `volume`, where a restore copies its history so that it outlives a reinstall: `"off"`, `"on"` (the volume labelled `atom-box` (ADR-0128; the folder inside it is `atom-restore-blackbox`), mounted or not; two such volumes are refused) or the absolute path of a folder (`config set blackbox.volume PATH`). The volume is not encrypted and is never partitioned or formatted by the program; what is copied and when: E.21.
- `check` (5.6): the limits of `atom-restore check`.
- `target`: the enrolled disks (5.2); `exclude`: the nested subvolumes, recreated empty on a restore (5.7).

### 5.2 One-time preparation (`atom-restore install`, `atom-restore disk enroll`)

`install`:

1. Run the checks of section 2.3, except the one for btrbk (the command that puts btrbk on a system cannot require it first; it checks btrbk itself, see 2). Report, but do not silently fix, a missing or wrong fstab line for the pool (E.5).
2. Copy `atom-restore` and `btrbk` to `/usr/local/bin`: the running single file (the command must be started from the built file, not from the sources), and the `btrbk` script found next to it (on the backup disk); without one next to it, an installed btrbk of at least 0.32 is kept. Details: Appendix E.11.
3. Write `config.json` (5.1): every key with its value or its default, and `user` from `SUDO_USER` when the file names none; a value the file has is never changed (`exclude add` may have created it with a single entry). Generate the btrbk config, install and enable the units.
4. Warn if snapper has a config for `/var/home`, and if compression is not active.
5. If the earlier `btrbk.timer` is enabled, offer `systemctl disable --now btrbk.timer` as a choice of the template (section 8), taken by default; its unit files and `/etc/btrbk/btrbk.conf` are left as they are. Two schedules must not run at once.
6. List files larger than 1 GiB inside the configured subvolumes, largest first (on the development machine: the 8.6 GiB ISO, appendix A #5), and suggest `exclude add`, next to the choice of the template that enables the timers. The send timer is enabled only after the user confirms (the template, or `--yes`); `exclude add` is therefore implemented before `install` enables anything. `install` writes the timers but enables only on `--enable-timers`, and only those whose command is implemented (E.11; both are, since E.13).

The plan of `install` says which build is put in place of which, and when the file run is the installed one itself, that nothing newer comes from it (ADR-0143).

**History of commands** (ADR-0146): each command that changes something (`install`, `send`, the actions of `disk`, `exclude`, `config set`, `capture`, `savepoint create` and `remove`, `restore path` and `system`) writes a start and an end entry to the system journal with `logger --journald`: `SYSLOG_IDENTIFIER=atom-restore-history`, a `MESSAGE_ID` per command, and fields `ATOM_RESTORE_` `COMMAND`, `PHASE`, `BUILD`, `ARGS`; before a restart that `restore system` asks for, an entry with `PHASE=reboot` (ADR-0152); at the end `EXIT`, `ERROR`, and `OLD`, `NEW` (`config set`) or `BACKUP` (`restore system`: the snapshot it restored from, where the history forks). Not in a dry run or without root. No secret is written. `send` appends the new entries to the file `atom-restore/history.jsonl` of the disk, and each copy to the black box to a file of the same name in the restore's directory: the lines of `journalctl -o json --all SYSLOG_IDENTIFIER=atom-restore-history _UID=0`, with `--output-fields` naming `MESSAGE`, `PRIORITY` and the fields above (ADR-0152), after the cursor of the last line, without those the file has; only added to; a cut last line is dropped; synced. A failure of either is a warning.

**The black box gets each entry at once** (ADR-0147): after an entry is written, the same is appended to the file `atom-restore-blackbox/history.jsonl` of the black box, if the configuration sets one: mounted if needed, synced, unmounted. A volume that is not connected is not said, and gets what it lacks with a later entry. `journalctl --sync` comes before every reading of the journal.

**The black box found now** (ADR-0145): `status` and `config set blackbox.volume` (also when nothing changes) say in one line what a restore would find: off, the volume with the label (and where it is mounted), none, several, or the folder.

**Nothing sends by itself** (ADR-0142): with a disk enrolled and the send timer not enabled or not running, `status`, a `send` a person runs (not the timer's or udev's `--if-connected`) and `disk adopt` end with the warning of 5.6 on stderr.

`disk enroll <device>`:

1. Print what is on the device: partitions, filesystems, labels, used space. Refuse if anything on it is mounted.
2. Require the user to type the device's size and model to confirm. There is no `--yes` for this step.
3. Create LUKS2; slot 0 is a passphrase entered twice; slot 1 is a generated key file stored under `/etc/atom-restore/keys/`.
4. Create btrfs, the directory layout of section 4.2, the marker and README.
5. Record the disk in `config.json`, install the udev rule, reload udev.
6. Print a reminder to store a LUKS header backup of both disks off-machine.

A disk that was never enrolled is ignored, whatever it contains.

`disk adopt <device> [--passphrase-file FILE]` (step C4; decided 2026-11-22, user: the lost key's slot is replaced): a disk enrolled by an earlier installation becomes this machine's, without formatting. Its key file was lost with the old system disk; the passphrase opens it.

1. Refuse unless the device is a LUKS container labelled `atom-restore-backup`, neither open nor mounted, and not part of the running system. Print what it holds: the marker's name and the snapshots on it, after step 3.
2. The passphrase is typed once on a terminal or read from `--passphrase-file`. It must open slot 0, where `disk enroll` put it (`cryptsetup open --test-passphrase --key-slot 0`); otherwise stop, nothing changed.
3. Open it with the passphrase, mount it read-only and read the marker by the same rule as `send` (E.14): its LUKS UUID is the device's, its btrfs UUID the mounted one's. A disk of that LUKS UUID in `config.json` (restored by B6) must have the same btrfs UUID; without one, the disk is recorded with the marker's name (another disk of that name stops the run). Unmount and close.
4. Say that a system that still has the old key file can no longer open the disk with it (the next step changes the LUKS header), and ask a yes/no question (ADR-0141). There is no `--yes`.
5. A new key file `/etc/atom-restore/keys/<luks-uuid>.key`; `cryptsetup luksKillSlot` of slot 1 (the lost key) when it is in use, then `luksAddKey --key-slot 1` of the new key file, both with the passphrase; check that the key file opens slot 1. Write the udev rule again and reload udev.

`disk remove <name>` (decided 2026-11-22, user; found when a backup disk had to move to a larger partition): this machine stops using an enrolled disk. `<name>` is the name `disk list` shows, or the LUKS UUID.

1. Print what goes and what stays. Goes: its entry in `config.json`, the disk's line of the udev rule, the key file `/etc/atom-restore/keys/<luks-uuid>.key`, the disk's entry in `state.json`. Stays: the disk itself, its LUKS header and every backup on it; it still opens with its passphrase (slot 0), and `disk adopt` registers it again (C4). Refuse while `send` runs (the lock).
2. Ask a yes/no question (ADR-0141). There is no `--yes`.
3. Remove the entry (validated, atomic), write the udev rule again and reload udev, delete the key file, remove the state entry. The disk need not be connected and is not touched when it is.
4. With no enrolled disk left, `send` from the timer finds nothing to do (5.5); say so, and that `disk enroll` adds one. Then ask once to stop the timers (`systemctl disable --now` of the enabled ones of `send` and `check`; no terminal: they stay); `install` turns them on again (ADR-0131).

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
    target /run/atom-restore/target/bazzite_home
  subvolume var
    target /run/atom-restore/target/bazzite_var

  group savepoint
  snapshot_preserve_min   all
  target_preserve_min     all
  subvolume home
    snapshot_name home-savepoint
    target /run/atom-restore/target/bazzite_home
  subvolume var
    snapshot_name var-savepoint
    target /run/atom-restore/target/bazzite_var
```

The exact placement of the options (global, volume or subvolume context, and whether `group` belongs on each subvolume) is fixed when the file is generated and checked with `btrbk -c … config print`; the text above states what each part must do (E.8).

What each side keeps:

- **The SSD keeps one mirror snapshot per subvolume**, the newest, which is also the last one sent: btrbk deletes the older ones after the transfer, and it never deletes the latest snapshot common to source and target (3.4). Its extra cost is what has changed since the last send. Because snapshots are taken only with the disk present, nothing accumulates while the disk is away, and the incremental chain never breaks: the parent is always on both sides.
- **The disk keeps the newest mirror snapshot and the first send of each day of the `target_keep` window.** btrbk's `Nd` keeps the first snapshot of today **and** of the N days before it, N+1 days in all (seen in `btrbk -n -S` on the host, 2026-11-20: `2d` kept the first of the 18th, 19th and 20th). The default `1d` therefore keeps the first send of today and of yesterday besides the newest, so a mistake noticed the next day can still be undone; a later send on the same day replaces the newest, not the first. After a longer absence only the newest remains, because btrbk counts days, not sends. The first version of D9 said `2d` for "today and yesterday", which was one day too many. `target_keep = "latest"` renders `target_preserve no` and keeps one copy.
- **Savepoints are kept on both sides until the user removes them** (`*_preserve_min all`; 5.9).

Before D9 there were two files, `btrbk-local.conf` for hourly snapshots and `btrbk-send.conf` for the transfer, because btrbk skips local cleanup when the target is absent (3.4); with a snapshot only at send time that case does not arise. The lesson of the first real `send` is kept: `target_preserve_min latest` makes every send end with the newest state on the disk (Appendix B).

Open detail: btrbk 0.32.7 has `send_compressed_data`; whether to enable it instead of recompressing on the target is decided after reading `btrbk.conf(5)` and measuring in the VM.

### 5.4 Capture bundle

`atom-restore capture` runs immediately before each snapshot (the mirror snapshot of `send` and every savepoint) and rewrites `/var/home/.atom-restore/capture/`:

| File | Content |
|---|---|
| `manifest.json` | bundle format version, atom-restore version, timestamp, hostname |
| `etc.tar` | `tar --numeric-owner --selinux --acls --xattrs --xattrs-include='*' --format=posix --sort=name --pax-option=delete=atime,delete=ctime --exclude=etc/atom-restore/keys -C / -c -f - etc` (why: Appendix E.1) |
| `etc-diff.txt` | `ostree admin config-diff` |
| `image.json` | `rpm-ostree status --json`: image reference, digest, version, layered packages |
| `kargs.txt` | `rpm-ostree kargs` |
| `machine.json` | DMI vendor/board/product UUID, Bluetooth adapter addresses, user name, UID, GID |
| `usr-lib-passwd`, `usr-lib-group`, `etc-passwd`, `etc-group` | copies of `/usr/lib/passwd`, `/usr/lib/group`, `/etc/passwd`, `/etc/group` (section 7.5 reads them as "captured `passwd`/`group`") |
| `flatpak-system.txt`, `flatpak-user.txt` | application ids with remote and branch |
| `subvolumes.json` | nested subvolumes inside `home` and `var`, with the no-CoW flag |
| `differences.json` | the list of differences: how the restored system will differ from this one, and why (E.23) |
| `usr-etc-sums.json` | the image's default of each entry that `etc-diff.txt` marks `M` (`/usr/etc/<path>`): sha256, or the target of a link; 7.6 flags only the defaults that changed |
| `selinux-local.txt` | `semanage export`: the local changes of SELinux (booleans, file contexts, ports), when SELinux is enabled; restored by 7.6 |
| `fstab`, `crypttab` | for reference only; never restored |

Directory and files are root-owned, mode 0700/0600: the bundle contains `/etc/shadow` and Wi-Fi keys.

Container recipes (`distrobox assemble` ini files) are user-maintained files in `home`. Recording their paths in `config.json` is deferred with step C3 (7.7, 2026-11-22); capture does not generate them.

### 5.5 Units

| Unit | Trigger | Action |
|---|---|---|
| `atom-restore-send.service` | udev: `ENV{ID_FS_TYPE}=="crypto_LUKS", ENV{ID_FS_UUID}=="<uuid>"` sets `SYSTEMD_WANTS`; and the timer below | `atom-restore send --if-connected` |
| `atom-restore-send.timer` | `send_every` (default daily), `Persistent=true` | starts `atom-restore-send.service`; `--if-connected` exits 0 without a word when no enrolled disk is connected; a disk that stays plugged in and has spun down is woken by the first read |
| `atom-restore-check.timer` | daily | `atom-restore check` |
| `atom-restore-notify@.service` | `OnFailure=` of `atom-restore-send.service` and `atom-restore-check.service` | notification with the failed unit's last log lines |

`atom-restore send`, in one process with cleanup in `finally`:

1. Take the lock; find the enrolled device by UUID.
2. `cryptsetup open --key-file`; mount at `/run/atom-restore/target` with `compress=zstd:3,noatime`.
3. Verify the marker file matches the enrolled target; abort if not.
4. `btrbk clean` (remove incomplete backups from an interrupted run); `capture`; `btrbk run mirror` (snapshot, transfer, cleanup on both sides); `btrbk resume savepoint` (send the savepoints the disk lacks, create nothing).
5. Refresh `atom-restore/` on the disk; write the result to `state.json`.
6. Unmount, `cryptsetup close`, notify ("safe to unplug" or the error).

Unlocking and mounting inside the tool, rather than through crypttab and mount units, keeps the whole sequence in one testable place. **[test T-plug]**

Two details differ from the list above, for reasons in E.16: the disk is mounted read-only until the marker has been checked, and `send` notifies only success, because a failed `send` fails its unit and `OnFailure=` notifies the error.

### 5.6 Notifications and monitoring

- Every result is logged to the journal and recorded in `state.json`; `atom-restore status` shows it. Desktop notifications are best effort on top of that.
- Delivery from a root service: `runuser -u <user> -- env DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/<uid>/bus notify-send …`; skipped silently when the user has no session. **[test T-notify]** (SELinux may interfere.)
- `atom-restore check` warns when: the newest backup **on any enrolled disk** is older than `max_backup_age_days` (each disk is judged by its own last success and named in the message); free space on the pool or, from the last recorded value, on a disk is below the threshold. (The warning about the hourly timer went with that timer, D9.)
- **State is kept per disk.** `state.json` has a `local` entry (last snapshot, pool usage) and `targets.<luks-uuid>` entries (name, last attempt, last success, snapshots sent, used and free bytes after the last send, the savepoints on the disk and those to remove from it); the savepoint labels are in their own file (5.9). `check` and `status` read a disk's figures only from its own entry. With two disks used in turn, the one in the cabinet is judged by its own last success, not by the other's; an enrolled disk without an entry is reported as "never backed up", not skipped.
- btrbk prunes by age, not by size, and btrfs quotas are deliberately not used. The free-space warning is the only guard against a full disk.

### 5.7 Exclusions

`atom-restore exclude add <path> [--nocow]` turns a directory into a nested subvolume: create a new subvolume beside it, move the content with `cp -a --reflink=always`, swap, remove the old directory after verification. The entry is stored in `config.json` and appears in `subvolumes.json`, so a restore can recreate it empty. Details, checks and measurements: Appendix E.9.

`atom-restore exclude remove <path>` is the reverse, for a recorded exclusion only: a plain directory beside it takes a verified copy, the two are swapped, the record leaves `config.json` and the old subvolume is removed after a second comparison (ADR-0148). The content is in the snapshots from the next one on. An exclusion whose directory is missing or plain again only loses its record.

**What is excluded in version 1.** Exclusions are added by hand; there is no built-in catalog of known heavy locations (decision of 2026-11-15, see Q15). The expected set is small:

| Path | When | Note |
|---|---|---|
| `~/.local/share/Steam/steamapps/common`, `…/steamapps/shadercache`, `…/steamapps/downloading` (and `…/steamapps/temp` where it exists) | before the first game is installed: create the directories empty with Steam closed, then exclude; `downloading` with no download running (decided 2026-11-22, user, Q23) | `steamapps/compatdata` and `userdata` hold saves and settings and stay in the snapshots; a download in progress is half a game and no data of the person's |
| `~/.cache` | from a text console without a graphical session | in a running session the directory is always in use and the busy check refuses; this is expected |
| `~/NoBackup` | at installation | one shared place for the user's own bulky, replaceable files (ISO images, large downloads, drafts). CoW stays on |
| a directory for VM disk images | when the first VM is created (M4) | separate from `~/NoBackup`, with `--nocow` |

Two kinds of exclusion, handled differently:

- **Directories a program knows** are excluded in place. Moving them into a shared subvolume behind a symlink is not done: programs delete and recreate cache directories, Steam and Flatpak sandboxes dislike links leading outside, and a restore would have to recreate the links as well.
- **The user's own files** go into `~/NoBackup`. The name says what happens to the content; it is not tied to the tool.

Safeguards that are part of version 1:

- `exclude add` warns and asks for confirmation when the path is a Steam directory at or above `steamapps` (it would take `compatdata` and `userdata` out of the backup). This is one hard-coded rule, not a catalog.
- `check` verifies that every recorded exclusion is still a subvolume. A program that deletes and recreates its directory turns it back into a plain directory, which silently returns to the snapshots; `check` warns, names the path and the commands that repair it or drop the record.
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

Not done, as before: quota-based pruning (it would delete history on its own, against D7; Q11), editing snapshots (a send parent must stay identical to its copy), deduplication, defragmentation (it breaks sharing with snapshots). Before D9 this section defined a change-rate budget with `find-new` measurement (Q12, T-ballast); a mirror has no long tail for it to watch, so it was dropped.

### 5.9 Savepoints

A savepoint is a snapshot the user asks for, kept until the user removes it: the only history under D9.

- `atom-restore savepoint create [<label>]`: `capture`, then `btrbk --preserve snapshot savepoint` (both `home` and `var`, one timestamp; `--preserve` keeps btrbk from reading the targets, which are not mounted, E.18). Then the manifest of the savepoint of `home`, by the recipe of standard tools (`home_manifest`, E.22, ADR-0088), into `/var/lib/atom-restore/manifests/`; it reads all of `home`. Works with the disk absent; the next `send` copies it, with its manifest, to every enrolled disk it is connected to. `remove` removes the manifest with the savepoint. The label goes into `/var/lib/atom-restore/savepoints.json` and, with each `send`, into `atom-restore/savepoints.json` on the disk, never into the name (btrbk names are `<snapshot_name>.<timestamp>`; E.18).
- `atom-restore savepoint list`: the savepoints on the SSD and, from the last send, on each disk, with label. The space one holds is shown by `remove` (measuring it walks every file, E.18). It reads only files that anyone may read, so it runs without root, like `list` (decided 2026-11-24, user).
- `atom-restore list` and `restore path` see savepoints like any snapshot and mark them (6); `--date` chooses among mirror snapshots and savepoints alike.
- `atom-restore savepoint remove <name>` (decided 2026-11-20, Q19), the one command that deletes a subvolume (section 8). `<name>` is the timestamp shown by `savepoint list`; it covers the `home` and `var` savepoint of that moment. **Naming it** (decided 2026-11-24, user, after a session on the host; clig.dev): the label is accepted too when exactly one savepoint has it, and a label that several have is refused with their names. Without a name, or with several words (a line pasted from `list`), the command lists the savepoints and ends with the command to type (`sudo atom-restore savepoint remove 20261123T0942`); it removes nothing it guessed. These answers need no root: the name is resolved before the checks that do. The command shows the label, the date and the space the removal frees on the SSD (`btrfs filesystem du -s`, exclusive part; no quotas), then asks `[y/n]` (no `--yes`). `--confirm NAME` answers yes in advance, for scripts, when NAME is the same savepoint again (its name or its label); another NAME is a usage error and nothing is changed. Without a terminal and without `--confirm` the answer is no, and the message names `--confirm`. It deletes the SSD copies with `btrfs subvolume delete` and records the name in `state.json` for every enrolled disk; the next `send` to a disk deletes its copies there, after the marker check. When a disk is connected, the command says so and gives `atom-restore send` to do that at once (decided in M3.5, E.18). A savepoint that is the only common parent of a transfer is still removable: the next mirror send takes the mirror snapshot as parent.

The mirror's own retention never touches a savepoint, because each section prunes only its own `snapshot_name` (3.4). **[test T-savepoint]**

---

