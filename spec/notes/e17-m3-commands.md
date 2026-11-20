### E.17 `list`, `restore path`, `status` (M3)

Modules `snapshots.py` (`list`, and the finding and choosing of snapshots), `restore_path.py` and `status.py`. `list` and `restore path` have the portable profile (E.4) and belong to the portable group of E.10; `status` has the profile "reads".

**Where snapshots are looked for.** Decided here, because the two commands must give the same answer on a foreign live system and on the machine itself: *either* on a backup disk opened and mounted by hand (`--backup-root DIR`: `DIR/bazzite_<subvolume>/<subvolume>.<time>`, whatever the `bazzite_*` directories are called), *or* in the local pool (`<pool>/<snapshot_dir>/`, the pool from `config.toml`, defaults when the file is missing), never both. With `--backup-root` the configuration is not read at all (a test puts garbage in it). `--from local` with a disk looks locally; `--from target` without `--backup-root` is exit 3 ("the disk, opened by hand"): `send` is the only command that opens a disk itself. To compare, run `list` twice. A directory is a snapshot when its name is `<subvolume>.<YYYYMMDDTHHMM>[_N]` (btrbk `timestamp_format long`; the time is local, with minute resolution, and `_N` marks a second snapshot in the same minute, the newer one).

**`list`.** One row per snapshot, oldest first: date (`2026-11-16 01:23`), subvolume, the image version, location. The version is that of `image.json` in the capture bundle inside the `home` snapshot (`.smartsnap/capture/`, 5.4), and the `var` snapshot of the same moment shows the version of its `home` partner (the bundle is root-only, so as an ordinary user the column is `-`). `--json` gives `date`, `subvolume`, `name`, `image_version`, `location`, `path` for each.

**`restore path <path>`.**

- **Which subvolume.** By the layout of 3.1, not by asking the system: `/home` is `/var/home`, which is the subvolume `home`; anything else under `/var` is `var`; a path anywhere else is refused. The path may therefore be given as it was on the machine that made the backup, on any system.
- **Which snapshot.** The newest of that subvolume, or the newest at or before `--date`. A date is `2026-11-14` (**the end of that day**, "as it was on that day"), `"2026-11-14 15:30"`, `2026-11-14T15:30` or btrbk's `20261114T1530`, local time. A date before the first snapshot says how far back they go. At the same moment the local copy wins. If the path is not in that snapshot the command says so, naming the snapshot, and changes nothing (it does not look for an older one that has it: `list` and `--date` do).
- **Where to.** Without `--to` the original place, whose directory must exist (otherwise: restore the directory first); a whole subvolume is never restored over itself (that is `restore system`). With `--to DIR` it goes into `DIR/<name>`, the directory made if needed; a whole subvolume goes to `DIR/<subvolume>`.
- **Nothing is overwritten (D7).** What is in the way is renamed to `<name>.before-restore.<YYYYMMDDTHHMMSS>` first (`-1`, `-2` if that name is taken), and the command says where it is. If the copy then fails, the message says where the previous version is and what is left to remove.
- **How.** `cp -a --reflink=auto`, so the mode, owner, times and xattrs of the snapshot are kept and a copy within one file system shares its extents. Then `restorecon -R` when `selinuxenabled` says yes. Into `/var/lib/containers` it refuses while `podman ps -q` (as root) lists a container. The destination is checked after the copy (exit 5 if it is not there).
- **`--dry-run`** prints the plan (the source, the destination, what is renamed) and changes nothing.

**`status`.** The state of `state.json` as text or `--json` (`local`, `timers`, `disks`): the last successful snapshot and the last failed attempt with its reason, the pool, whether the two timers are enabled, and for every enrolled disk, by its own entry, whether it is connected and as what, the last backup, what it held, the free space, and the last failure. A disk without an entry is "never backed up". Since D9 (M3.5): the local part is the last snapshot taken by `send` and the savepoints of this machine; the timers are `smartsnap-send.timer` and `smartsnap-check.timer`. The budget of 5.8 and `space` were dropped with D9. `list` has a fifth column, KIND: `mirror`, or `savepoint <name> "<label>"` (E.18); the JSON rows gain `kind` and `label`.

**Tests** (`test_snapshots.py` 28, `test_restore_path.py` 32, `test_status.py` 9): on a temporary root, with `FsRunner` (`helpers`), a fake runner whose `cp`, `mv` and `mkdir` really run on that tree and refuse any path outside it. They cover the places snapshots are looked for (and that the configuration is not read with a disk), the versions, dates, the choice of a snapshot, the paths, every refusal with the check that nothing changed, the renaming and its numbering, that mode and time survive, `--to`, a disk without a configuration (T-portable as far as a unit test goes), the dry run, containers, SELinux, failed copies, and the text and JSON of `status`. **First real run (2026-11-16, development machine), passed:** `list` shows the image version (`44.20261012.1`) for `home` and `var` alike when run as root; `status` shows the timers, the pool and the disk as connected; a file written, snapshotted with `snapshot`, changed and restored in place came back as `v1` with `v2` beside it as `.before-restore.<time>`; the directory `/var/lib/smartsnap` was restored into a scratch directory with its SELinux label (`var_lib_t`). The `.before-restore` suffix is the time of the restore in **UTC** (`ctx.now()`), while the names of the snapshots are btrbk's local time: a difference of the time zone, not a mistake. A restore from the backup disk opened by hand (`list --backup-root` with the version column, `restore path --backup-root`) passed too. **T-portable passed:** in a `python:3.9-slim` container (no configuration, no Bazzite, the disk mounted read-only) the built single file ran `restore path /var/lib/smartsnap --backup-root /mnt --to …` and `list --backup-root /mnt` with the image version column. The first try was refused by SELinux, which has nothing to do with smartsnap: the container needs `--security-opt label=disable` to read a file from a home directory.

**Not covered by unit tests:** a real restore on the machine, and on a foreign system with Python 3.9. The host procedure (M3 "done when"; the disk is `/dev/disk/by-id/<…>-part2`, its key file `/etc/smartsnap/keys/<luks-uuid>.key`):

```
python3 tools/build.py && sudo build/smartsnap install
sudo build/smartsnap list ; sudo build/smartsnap status
# a file, in place: the previous version stays beside it
echo v1 > ~/restore-test.txt ; sudo build/smartsnap snapshot ; echo v2 > ~/restore-test.txt
sudo build/smartsnap restore path ~/restore-test.txt ; cat ~/restore-test.txt ~/restore-test.txt.before-restore.*   # v1, then v2
# a directory of var, into a scratch place
sudo build/smartsnap restore path /var/lib/smartsnap --to /var/tmp/restore-var ; ls -lZ /var/tmp/restore-var/smartsnap
# from the backup disk opened by hand
sudo cryptsetup open --key-file <key file> <disk> t ; sudo mount -o ro /dev/mapper/t /mnt
sudo build/smartsnap list --backup-root /mnt
sudo build/smartsnap restore path ~/restore-test.txt --backup-root /mnt --to /var/tmp/restore-disk
# T-portable: the same, on Python 3.9 with no configuration and no Bazzite (a container stands in for a live system)
sudo podman run --rm -v /mnt:/mnt:ro -v /var/tmp:/var/tmp -v $PWD/build/smartsnap:/smartsnap:ro docker.io/library/python:3.9-slim \
     python3 /smartsnap restore path /home/pedro/restore-test.txt --backup-root /mnt --to /var/tmp/restore-portable
sudo umount /mnt ; sudo cryptsetup close t ; rm ~/restore-test.txt*
```
