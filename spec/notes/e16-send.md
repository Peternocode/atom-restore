### E.16 `send`, the backup target

Modules `send.py` (the command), `target.py` (what an enrolled disk looks like and how to recognise it; `disk enroll`
writes it, `send` checks it) and `blockdev.luks_devices` (which enrolled disks are connected). Profile `SEND`:
"changes" with `lock_wait` 600 (E.4). The btrbk configuration is `/etc/atom-restore/btrbk.conf` (5.3, E.8).

**Why `send` waits for the lock.** udev and the timer start it, so nobody is there to retry. An `exclude add`, a
`capture` or a `savepoint create` that happens to be running is no reason to fail and notify; `send` waits up to 10
minutes, then exits 3 naming the holder.

**Which disks.** Every enrolled disk that is connected, in the order of `config.json`, found by LUKS UUID
(`luks_devices`). A LUKS disk that is not enrolled is not in the list, so it is never opened (T-foreign). None
enrolled, `install` not run, or none connected is exit 3 and nothing is run; with `--if-connected` (what the unit runs,
from udev and from the timer, 5.5) the last two are exit 0 without output. **Two disks used in turn** (Q21): the SSD
keeps one mirror snapshot, the parent of the disk sent to last, so the other disk gets a full transfer, without data
loss.

**Sequence for one disk** (`send_one`; the cleanup is in `finally`, so a failure never leaves the disk mounted or
open):

1. `cryptsetup open --key-file /etc/atom-restore/keys/<luks-uuid>.key <device> atom-restore-target`. A missing key file is
   said before anything is opened.
2. `mount -o ro,compress=zstd:3,noatime /dev/mapper/atom-restore-target /run/atom-restore/target`. **Deviation from 5.5:
   read-only first.** Nothing is written to a disk until it has proved to be the enrolled one.
3. `target.check_marker`: `.atom-restore-target` is read by `target.parse_marker` (E.14: exists, `tool`, `format` 1),
   names this LUKS UUID, and **both** the marker and the mounted file system (`findmnt -o UUID`) have the enrolled
   btrfs UUID; the marker alone would pass a copy of the file onto another file system. Then the directories
   `atom-restore/` and `bazzite_<subvolume>` for every configured subvolume must exist; `send` never creates them (only
   `disk enroll` lays a disk out).
4. `mount -o remount,rw`.
5. Delete the savepoints listed in `targets.<luks-uuid>.savepoints_to_remove` (put there by `savepoint remove`, E.18):
   `btrfs subvolume delete <mount>/bazzite_<sv>/<sv>-savepoint.<name>` for each subvolume where it exists; one already
   gone is fine. Then `btrbk clean` (incomplete backups of an interrupted run); `capture` (the bundle goes into the
   snapshot about to be taken, E.12); `btrbk run mirror` (snapshot of `home` and `var`, transfer, the retention on both
   sides, 5.3); `btrbk resume savepoint` (the savepoints the disk lacks, nothing created). While each runs, the
   receives btrbk starts are counted beside the stream (`transfer.watch`, `<disk>: sending`, E.21, ADR-0093; btrbk's
   own `--progress` needs `mbuffer`, which the images lack). The output is shown; a
   non-zero exit is a failure with the end of stderr (btrbk exits 10 when a task aborted). The "Backup Summary" of
   `run` and `resume` is parsed by `parsers.parse_btrbk_summary` (`***` received without a parent, `>>>`
   incrementally, `---` deleted, `!!!` an error) and added up into the counts; a summary with an error line is a
   failure even when the exit status is 0.
6. `refresh_tool`: `README.txt` written anew (E.22); to `atom-restore/` on the disk, `atom-restore`, `btrbk`, `config.json`
   (the one in use), `differences.json` (the list of the capture this send took, E.23), `savepoints.json` (from `/var/lib/atom-restore/`) and `generated/<name>` for every file of
   `render_all` (E.8). A file that already has these bytes and mode is not rewritten. **A source that is missing (a
   run from the sources, not from the installed file) is a warning**, printed and counted in `state.json`, not a
   failure: the backup itself succeeded.
7. The savepoint names found on the disk; used and free bytes of the disk (`statvfs`); then `umount`, `cryptsetup
   close`, by the release of the opened disk (E.14: a `umount` that fails is repeated as `umount -l`; every release
   failure is logged and never hides the real error).

**State** (`targets.<luks-uuid>`, 5.6, E.12; the key is the UUID as written in `config.json`, as `check` and `disk list`
look it up): `name`, `last_attempt`, `last_ok`, `last_error`, `last_success` (kept when a later run fails),
`snapshots_sent`, `snapshots_full`, `snapshots_deleted`, `warnings`, `used_bytes`, `free_bytes`, `savepoints` (found on
the disk), `savepoints_to_remove` (the removed ones leave it; a failed send keeps it as it was); `local` gets the mirror
snapshot (E.12). A failure of one disk is recorded and the next disk is still tried; the command ends with exit 1
naming the disks that failed.

**Notification.** After a success: "atom-restore: <name> is backed up", with the counts and "Safe to unplug the disk"
(`notify_user`, normal urgency, only when `user` is set). **Deviation from 5.5: the error is not notified by `send`
itself.** A failed `send` fails `atom-restore-send.service`, and `OnFailure=` (E.8) notifies with the last lines of its
log; a second notification from the command would say the same thing twice. Run by hand, the error is on the terminal.

**A disk in use** (T-hands-off, 9.2). Before opening, `send` asks `lsblk` for mappings on the disk's device
(`blockdev.open_mappings`, after `release_stale` has closed its own). One of another name means the person is working
on the disk: `send` refuses (a failure, so a run from the timer notifies), names the mapping, its mount points and the
commands to finish (`umount …; cryptsetup close …`), and the way to keep atom-restore away (`render.HANDS_OFF`). Nothing is
opened, mounted or written.

**Leftovers (T-plug).** A disk pulled out during the transfer, or a killed `send`, leaves the mount at
`/run/atom-restore/target` and the mapping `/dev/mapper/atom-restore-target`. `release_stale` runs first, before any disk is
touched: if either is there it is unmounted (lazily if it must be) and closed, with a warning; if the mapping is still
there after that, the command stops with the commands to run by hand. The incomplete backup on the disk is removed by
the next `btrbk clean`.

**Dry run** prints, for each connected disk, the commands above (read-only questions are asked, nothing is opened,
mounted or written; no state is recorded).

**On the host** [host]: the sequence, `--dry-run`, incremental transfers (`snapshots_full` 0) and the release of the
disk (2026-11-16); `target_preserve_min latest` (E.8) is what makes every send transfer the newest snapshot
(2026-11-16); T-foreign: an edited `target_id` is refused, nothing left mounted or open (2026-11-16); T-plug: a disk
pulled out and plugged in again is released and sent by the udev-started service, whatever its kernel name
(2026-11-16); T-notify from the system service (2026-11-16); an interrupted transfer of `var` is removed by the next
`clean`, which then sends incrementally from the last common snapshot (2026-11-21). The summaries are in
`tests/fixtures/`.

**Tests** (`test_send.py`, `test_target.py`, and in `test_parsers.py`, `test_context.py`): the commands and their order, the state, the notification, the refresh and its idempotence, each reason for refusing a foreign disk (no marker, another disk's marker, a marker on another file system, missing directories) with the checks that nothing was made writable and everything was released, an unenrolled disk never opened, failures of `clean` and `resume`, an error in the summary with exit 0, a missing key, failing cleanup, two disks with one failing, the preconditions, the profile, the dry run, and the leftovers of an interrupted run. **Not covered by unit tests: that `cryptsetup`, `mount` and `btrbk` accept these arguments and behave so on a real disk.** That is the host run of T-plug and T-foreign (M2 "done when"), by the user with a real disk:

```
sudo build/atom-restore install --enable-timers        # once, from the built file
sudo build/atom-restore disk enroll /dev/sdX2          # a disk that may be erased
sudo build/atom-restore send --dry-run                 # the commands
sudo build/atom-restore send                           # the first, full transfer; then read the disk: ls /run/atom-restore/target is gone, so
                                                    #   sudo cryptsetup open --key-file /etc/atom-restore/keys/<uuid>.key /dev/sdX2 t; sudo mount /dev/mapper/t /mnt
sudo build/atom-restore send                           # again: incremental, quick, `snapshots_full` 0 in state.json
# T-plug: start a send, pull the disk out, plug it in: the udev rule starts a send that cleans up and finishes
# T-foreign: edit the marker (target_id) on the mounted disk, send: refused, nothing written, nothing left mounted
```
