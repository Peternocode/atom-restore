### E.16 `send`, the backup target (M2, step 7)

Modules `send.py` (the command), `target.py` (what an enrolled disk looks like and how to recognise it; `disk enroll` writes it, `send` checks it) and `blockdev.luks_devices` (which enrolled disks are connected). Profile `SEND` = "changes" with `lock_wait` 600, the same as the scheduled `snapshot` (E.12).

**Why `send` waits for the lock.** udev starts it when a disk is plugged in, so nobody is there to retry. An hourly snapshot or an `exclude add` that happens to be running is no reason to fail and notify; `send` waits up to 10 minutes, then exits 3 naming the holder.

**Which disks.** Every enrolled disk that is connected, in the order of `config.toml`, found by LUKS UUID (`luks_devices`). A LUKS disk that is not enrolled is not in the list, so it is never opened (T-foreign). None enrolled, `install` not run, or none connected is exit 3 and nothing is run.

**Sequence for one disk** (`send_one`; the cleanup is in `finally`, so a failure never leaves the disk mounted or open):

1. `cryptsetup open --key-file /etc/smartsnap/keys/<luks-uuid>.key <device> smartsnap-target`. A missing key file is said before anything is opened.
2. `mount -o ro,compress=zstd:3,noatime /dev/mapper/smartsnap-target /run/smartsnap/target`. **Deviation from 5.5: read-only first.** Nothing is written to a disk until it has proved to be the enrolled one.
3. `target.check_marker`: `.smartsnap-target` exists, is a smartsnap marker (`tool`, `format` 1), names this LUKS UUID, and **both** the marker and the mounted file system (`findmnt -o UUID`) have the enrolled btrfs UUID. The marker alone would pass a copy of the file onto another file system. Then the directories `smartsnap/` and `bazzite_<subvolume>` for every configured subvolume must exist; `send` never creates them (only `disk enroll` lays a disk out).
4. `mount -o remount,rw`.
5. `btrbk -c /etc/smartsnap/btrbk-send.conf clean` (incomplete backups of an interrupted run), then `resume` (E.12: it also applies the retention). The output of both is shown. A non-zero exit is a failure with the end of stderr; btrbk exits with 10 when a task aborted. The "Backup Summary" of `resume` is parsed by `parsers.parse_btrbk_summary` (format from the btrbk 0.32.7 source, `tests/fixtures/btrbk-summary.txt` is synthetic until the first real run is recorded): `***` received without a parent, `>>>` incrementally, `---` deleted, `!!!` an error; a summary with an error line is a failure even when the exit status is 0.
6. `refresh_tool`: to `smartsnap/` on the disk, `smartsnap`, `btrbk`, `config.toml` (the one in use) and `generated/<name>` for every file of `render_all` (E.8). A file that already has these bytes and mode is not rewritten. **A source that is missing (a run from the sources, not from the installed file) is a warning**, printed and counted in `state.json`, not a failure: the backup itself succeeded.
7. Used and free bytes of the disk (`statvfs`), then `umount`, `cryptsetup close`. A `umount` that fails is repeated as `umount -l`; every cleanup failure is logged and never hides the real error.

**State** (`targets.<luks-uuid>`, 5.6, E.12; the key is the UUID as written in `config.toml`, as `check` and `disk list` look it up): `name`, `last_attempt`, `last_ok`, `last_error`, `last_success` (kept when a later run fails), `snapshots_sent`, `snapshots_full`, `snapshots_deleted`, `warnings`, `used_bytes`, `free_bytes`. A failure of one disk is recorded and the next disk is still tried; the command ends with exit 1 naming the disks that failed. The recorded rate of change (5.6) comes with `status` (M3).

**Notification.** After a success: "smartsnap: <name> is backed up", with the counts and "Safe to unplug the disk" (`notify_user`, normal urgency, only when `user` is set). **Deviation from 5.5: the error is not notified by `send` itself.** A failed `send` fails `smartsnap-send.service`, and `OnFailure=` (E.8) notifies with the last lines of its log; a second notification from the command would say the same thing twice. Run by hand, the error is on the terminal.

**Leftovers (T-plug).** A disk pulled out during the transfer, or a killed `send`, leaves the mount at `/run/smartsnap/target` and the mapping `/dev/mapper/smartsnap-target`. `release_stale` runs first, before any disk is touched: if either is there it is unmounted (lazily if it must be) and closed, with a warning; if the mapping is still there after that, the command stops with the commands to run by hand. The incomplete backup on the disk is removed by the next `btrbk clean`.

**Dry run** prints, for each connected disk, the commands above (read-only questions are asked, nothing is opened, mounted or written; no state is recorded).

**First real run (2026-11-16, development machine, a 74.5 GiB USB disk enrolled with `--passphrase-file` and the phrase on stdin).** `snapshot`, `send --dry-run` and `send` worked as described: five snapshots sent (two full, three incremental: `home` of 14, 15 and 16 November, `var` of 15 and 16), the disk was released, `check` reported nothing; the transfer of about 38 GiB took no more than 12 minutes. The second `send` after a new `snapshot` sent **nothing**, which was the finding: the target schedule keeps the first snapshot of a day and `target_preserve_min no` kept nothing else (5.3), so the snapshots of 01:11 and 01:23 were not sent. Changed to `target_preserve_min latest` (E.8, appendix B) and **confirmed the same night**: the next `send` sent exactly the two missing snapshots, incrementally (`snapshots_full` 0). The two summaries are recorded in `tests/fixtures/`. **T-foreign passed on the real disk:** with the `target_id` of the marker edited, `send` refused ("names another disk"), exit 1, and afterwards nothing was mounted and `/dev/mapper/smartsnap-target` was gone. Not yet seen on a real disk: the retention deleting on the target, the notification (not reported), T-plug. The hourly timer and the daily check were already enabled and running on this machine, and the old `btrbk.timer` is disabled.

**Known problem, open (Q16 in `10-plan.md`).** btrbk's lock file (`/run/lock/btrbk.lock`) is shared by both configs on purpose, and the smartsnap lock is held for the whole `send`. A first full transfer is long (38 GiB took about 12 minutes here, over USB; a larger `home` takes hours), during which the hourly `snapshot` waits 10 minutes and fails, and notifies, every hour.

**Tests** (`test_send.py` 30, `test_target.py` 6, and in `test_parsers.py`, `test_context.py`): the commands and their order, the state, the notification, the refresh and its idempotence, each reason for refusing a foreign disk (no marker, another disk's marker, a marker on another file system, missing directories) with the checks that nothing was made writable and everything was released, an unenrolled disk never opened, failures of `clean` and `resume`, an error in the summary with exit 0, a missing key, failing cleanup, two disks with one failing, the preconditions, the profile, the dry run, and the leftovers of an interrupted run. **Not covered by unit tests: that `cryptsetup`, `mount` and `btrbk` accept these arguments and behave so on a real disk.** That is the host run of T-plug and T-foreign (M2 "done when"), by the user with a real disk:

```
sudo build/smartsnap install --enable-timers        # once, from the built file
sudo build/smartsnap disk enroll /dev/sdX2          # a disk that may be erased
sudo build/smartsnap send --dry-run                 # the commands
sudo build/smartsnap send                           # the first, full transfer; then read the disk: ls /run/smartsnap/target is gone, so
                                                    #   sudo cryptsetup open --key-file /etc/smartsnap/keys/<uuid>.key /dev/sdX2 t; sudo mount /dev/mapper/t /mnt
sudo build/smartsnap send                           # again: incremental, quick, `snapshots_full` 0 in state.json
# T-plug: start a send, pull the disk out, plug it in: the udev rule starts a send that cleans up and finishes
# T-foreign: edit the marker (target_id) on the mounted disk, send: refused, nothing written, nothing left mounted
```
