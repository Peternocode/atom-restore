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
  | `config` | `Config` and its tables, loading, validation | errors |
  | `config_edit` | edits of `config.toml` (below) | errors, files, config |
  | `context` | `Host` (file access with an injectable root), `Context`, `resolve_user`, `pool_usage`, `unit_enabled`, the subvolume questions (`is_subvolume`, `subvolume_info`), `mv_has_exchange`, `selinux_enabled`, the system's device and the pool's fstab line (E.5) | errors, runner, config, parsers |
  | `lock` | the smartsnap lock | errors |
  | `ui` | the questions of section 8: `terminal_line`, `yes_no`, `confirm`, the template `choose` | — |
  | `text` | text for people: `human_size`, the one format of sizes, and `columns`, the one way of aligning a table (ADR-0069) | — |
  | `fstree` | comparing two directory trees (E.9; B7 uses it too), and the size of a tree as `du -sx` counts it (`allocated`, E.23) | — |
  | `preflight` | the checks of 2.3, and `pool_mount_problem` on its own (E.5) | core |
  | `differences` | the list of differences: the rules of the program, the exclusions, the nested subvolumes, their sizes, the text people read and `smartsnap differences` (E.23) | core, fstree, render, snapshots |
  | `capture` | 5.4 | core, differences |
  | `blockdev` | block devices: `lsblk` entries, the disks the system stands on, the connected LUKS disks (E.14) | core |
  | `render` | generated files (E.8) | config, parsers |
  | `exclude` | 5.7 | core, config_edit, fstree, ui |
  | `install` | 5.2, E.11 | core, capture, config_edit, differences, preflight, render, ui |
  | `state` | `state.json` (E.12) | files |
  | `snapshot` | taking a snapshot: capture, then btrbk on one group; used by `send` and `savepoint` (5.3, D9, E.12) | core, capture, render, state |
  | `notify` | 5.6, E.13 | core |
  | `check` | 5.6, E.13 | core, exclude, render, state |
  | `target` | the layout of a backup disk, its marker, its passphrase, and opening and mounting it (4.2, E.14, E.16) | core, render |
  | `snapshots` | `list`, finding and choosing snapshots (6, E.17) | core |
  | `restore_path` | `restore path` (6, E.17) | core, snapshots |
  | `status` | `status` (5.6, E.17) | core, blockdev, render, snapshots, state, ui |
  | `disk` | 5.2, E.14 | core, blockdev, config_edit, render, state, target, ui |
  | `send` | 5.5, E.16 | core, blockdev, differences, notify, render, snapshot, snapshots, state, target, ui |
| `savepoint` | `savepoint create`, `list`, `remove` (5.9, E.18) | core, blockdev, render, snapshot, snapshots, state, ui |
  | `bundle` | reading and verifying a capture bundle inside a `home` snapshot (E.2, E.21) | core |
  | `progress` | the state of `restore system`, its steps, the exchange of a live subvolume with its restored copy, the reboots, and the template of section 8 for its resumable steps (7.2, E.21) | core, ui |
  | `restore_os` | phase A of `restore system`, the operating system (7.3, E.21) | core, bundle, differences, progress |
  | `restore_accounts` | step B6 of `restore system`, the accounts merged by name (7.6, ADR-0063) | core, differences, progress |
  | `restore_selinux` | step B6 of `restore system`, the local changes of SELinux (7.6) | core, bundle, progress |
  | `restore_etc` | step B6 of `restore system`, transferring `/etc` (7.6, E.21) | core, bundle, capture, differences, progress, restore_accounts |
  | `restore_after` | phase C of `restore system`, after the reboot B9 (7.7, E.21) | core, blockdev, bundle, progress, restore_var, ui |
  | `restore_var` | step B7 of `restore system`, the directories taken from `var` (7.5, E.21) | core, bundle, capture, differences, fstree, progress, ui |
  | `restore_disk` | the backup disk of `restore system`: `--device` opens it read-only, the LUKS UUID that names it after a reboot (7.1, E.21) | core, blockdev, target |
  | `compare` | the whole difference between a backup and the system it is restored onto, its summary and its file (7.8, ADR-0071) | core, bundle, differences, restore_etc, restore_os |
  | `restore_system` | `restore system` (7, E.21): the command, the pool, the choice of the backup, phase B, the order of the phases | core, bundle, compare, preflight, progress, render, restore_accounts, restore_after, restore_disk, restore_etc, restore_os, restore_selinux, restore_var, snapshots, ui |
  | `cli` | the parser, the command table, `main` | everything |

  "Core" is `errors`, `runner`, `parsers`, `files`, `config`, `context`, `text`. A command lives in its own module, which holds both the logic and its `cmd_*` handler (normal output is printed there). A module of one command may use another when the spec composes them (`send` and `savepoint` run `capture` through `snapshot`). A helper that two commands need moves into the core when the second one appears, not before (for example `is_subvolume` and `mv_has_exchange`, first in `exclude`, in `context` since `restore system`). Processes are started only by `runner`, the one module that imports `subprocess`; every import is the standard library or the package itself (the program's zone, 4.3). `test_architecture` checks both.
- **The source of each module** (M17, ADR-0076, proposed). The two axes of the inventory (ADR-0074, the rules in
  step 0 of `spec/changes/m17-inventory-of-prior-art/tasks.md`): **why** a module exists, `core` with the decision of
  the user it carries (a D of 1.2 or an accepted record with `decision-makers: [user]`), `supporting` or `generic`;
  and **how** each part of it is made, `dependency`, `prior art` or `own`. A `prior art` source names its model and
  what is taken; an `own` source begins with `searched:` (what was looked at, and why it was not taken) or `needs its
  own:` (why nothing outside can do it). `candidate:` in a source names a dependency or a model found and not taken,
  which makes the part one to look at again (ADR-0075). A search of 2026-11-29 is written `(searched)`; a model named
  from knowledge and not yet searched is written `(to check)`. `test_architecture` reads the table: every module has
  its rows, the values are of the lists above, `core` names its decision, no source is empty:

  | Module | Why | Part | How | Source |
  |---|---|---|---|---|
  | `errors` | supporting | the exit codes 0 to 5 of section 8 | own | searched: sysexits.h (64 to 78; deprecated by FreeBSD, advised against by OpenBSD) (searched); not taken: section 8 keeps the small numbers |
  | `errors` | supporting | one exception class per exit code | own | needs its own: the codes are the project's contract (section 8) |
  | `runner` | generic | starting commands without a shell, their log | dependency | `subprocess` |
  | `runner` | generic | the dry run that skips a call written `mutating=True` | prior art | `make -n`, `rsync -n`, Ansible check mode: what would change is reported and nothing is changed (searched); taken: the report; not: a per-call override |
  | `parsers` | supporting | the tools with a machine format: `lsblk -J`, `findmnt -J`, `rpm-ostree status --json` | dependency | `json`, the tools' own JSON |
  | `parsers` | supporting | `btrfs subvolume show`, `btrfs filesystem du` | own | searched: python-btrfs (pure Python, standard library only, LGPL-3.0, the kernel's ioctls) (searched); candidate: python-btrfs (4.3, ADR-0015; the licence is Q27) |
  | `parsers` | supporting | the text of btrbk, `config-diff`, `lsattr`, `semanage export`, `bluetoothctl list` | own | needs its own: these tools print no machine format and no library reads them; each parser is tested on a recording (E.6) |
  | `parsers` | supporting | `passwd`, `group`, fstab, mountinfo of a file that is not the running system's | own | searched: `pwd`, `grp` read only the running system's databases; libmount has no Python binding in the standard library |
  | `files` | generic | `atomic_write`, `write_new`, `fsync_dir` | prior art | a temporary file in the same directory, fsync, rename, fsync of the directory, as atomic-write libraries of Rust and Go do it (searched); taken: the four steps |
  | `config` | supporting | the model of 5.1 and its defaults | own | needs its own: the keys are the project's (5.1, E.3) |
  | `config` | supporting | reading TOML | dependency | `tomllib` |
  | `config` | supporting | the validation | own | searched: jsonschema (needs rpds-py, compiled Rust) (searched), pydantic (a compiled core) (to check); not taken: 4.3 takes only pure Python |
  | `config_edit` | generic | appends and inserts into the person's TOML, never rewrites | own | searched: tomlkit (pure Python, keeps comments, whitespace and order; one case of an array of tables is moved) (searched); candidate: tomlkit (4.3, ADR-0015) |
  | `context` | supporting | `Host` with a root that tests replace, the clock | own | needs its own: the seam of the unit tests (E.15) |
  | `context` | supporting | the subvolume questions, `mv --exchange`, SELinux, units, usage | dependency | `btrfs subvolume show`, `mv`, `selinuxenabled`, `systemctl is-enabled`, `os.statvfs`; candidate: python-btrfs for the subvolume questions |
  | `lock` | generic | one changing command at a time, released by the kernel | dependency | `fcntl.flock` |
  | `lock` | generic | refuse at once and name the holder, or wait | prior art | flock(1): `-n` fails at once, `-w` waits (searched); taken: both modes; not: its exit code 1 (section 8 gives 3); the holder written into the file: own |
  | `ui` | generic | the questions of section 8: `[y/N]`, nothing asked without a terminal, the template of choices | prior art | clig.dev, GNU, apt, dnf, pacman, Anaconda, Calamares (section 8, checked 2026-11-22; not in a record) |
  | `text` | generic | the format of sizes, the alignment of columns | prior art | ADR-0069 |
  | `fstree` | generic | comparing two trees | own | searched: `rsync -n -a -HAX --itemize-changes` (bup's `compare-trees` uses `rsync -niaHAX`), tdiff (searched); candidate: rsync, in the image |
  | `fstree` | generic | the size of a tree as `du -sx` counts it | prior art | `du -sx` (ADR-0070); candidate: `du -sxB1`, in the image |
  | `preflight` | supporting | the checks of 2.3 | own | needs its own: the supported layout is the project's (2.3) |
  | `preflight` | supporting | what the checks ask | dependency | `rpm-ostree status --json`, `/run/ostree-booted`, `findmnt`, `btrbk --version` |
  | `preflight` | supporting | the flagships and the warning of another image | own | needs its own: the list of tested images (ADR-0037, ADR-0038) |
  | `differences` | core (ADR-0042) | the rules of the program and their reasons | own | needs its own: the list is the project's value (ADR-0042); its model, the system exclusions of Time Machine (to check, step 2) |
  | `differences` | core (ADR-0042) | the sizes of the rows | prior art | `du -sx` (ADR-0070) |
  | `differences` | core (ADR-0042) | the text people read | prior art | ADR-0070 |
  | `capture` | core (D3, ADR-0042) | what the bundle holds (5.4) | own | needs its own: what the restore by the list needs (ADR-0042) |
  | `capture` | core (D3, ADR-0042) | the content | dependency | `tar`, `ostree admin config-diff`, `rpm-ostree status --json`, `semanage export`, `flatpak list`, the DMI of sysfs, `bluetoothctl list` |
  | `capture` | core (D3, ADR-0042) | the manifest of sums, the bundle replaced only when it changed | prior art | BagIt, RFC 8493: a manifest of checksums, valid when every sum is verified (searched); taken: the manifest; not: the layout of a bag |
  | `blockdev` | generic | the disks, the devices under the system, the LUKS containers | dependency | `lsblk --json` |
  | `render` | supporting | the text of `btrbk.conf`, the units, the udev rule | own | needs its own: the content is the project's configuration (5.3, 5.5) |
  | `render` | supporting | the header of a generated file | prior art | Go's `Code generated … DO NOT EDIT.` and protoc's `DO NOT EDIT!` (searched); taken: the warning in the first line; not: Go's exact form |
  | `exclude` | core (D4) | create, copy with reflinks, verify, exchange, remove | prior art | the recipe of the btrfs lists for a directory into a subvolume: move aside, `subvolume create`, `cp -a --reflink=always`, verify, delete (searched); taken: the steps and `--reflink=always`; not: the move aside (here the exchange, D7) |
  | `exclude` | core (D4) | the checks before: mounts, external hard links, open files, no-CoW | own | searched: the recipe (searched) has none of them; they are what makes it safe on a live `home` |
  | `exclude` | core (D4) | the rule of the Steam saves | own | needs its own: one fixed rule of 5.7 |
  | `install` | supporting | the plan, shown, then applied | prior art | `terraform plan` and `apply`: the plan shown, then confirmed (searched); taken: the plan first; not: a saved plan file |
  | `install` | supporting | the template of choices | prior art | section 8 (`ui`) |
  | `install` | supporting | the checks of the layout: fstab, compression, snapper, large files | own | needs its own: the layout of 2.3 |
  | `state` | supporting | the shape of `state.json` | own | needs its own: what the runs record (5.6, E.12) |
  | `state` | supporting | a damaged file set aside | prior art | Firefox moves a damaged `places.sqlite` to `places.sqlite.corrupt` and starts empty (searched); taken: set aside, start empty |
  | `snapshot` | core (D9) | the snapshot of one group | dependency | btrbk (D1) |
  | `snapshot` | core (D9) | the bundle written before the snapshot | own | needs its own: the bundle travels inside `home` (5.4) |
  | `notify` | generic | a desktop notification when a unit fails | dependency | `OnFailure=` of systemd, `runuser`, `notify-send` |
  | `check` | supporting | the limits of 5.6 in sentences | own | needs its own: the limits are the project's (5.6) |
  | `target` | core (D5, D6) | open, mount, release a disk | dependency | `cryptsetup open`, `mount`, `umount -l`, `cryptsetup close` |
  | `target` | core (D5, D6) | the marker that binds a disk to its enrollment | own | needs its own: D6 (E.14) |
  | `target` | core (D5, D6) | the README of the disk | own | needs its own: what a person without the machine reads (E.22) |
  | `snapshots` | supporting | finding and choosing a snapshot by date | own | searched: `btrbk list` (needs btrbk and its configuration, which D8 does not assume) |
  | `snapshots` | supporting | the forms of `--date` | dependency | `datetime.strptime` |
  | `restore_path` | core (D7, D8) | the plan, the copy beside the old one | own | needs its own: D7 |
  | `restore_path` | core (D7, D8) | the copy | dependency | `cp -a --reflink`, `restorecon` |
  | `status` | supporting | the report of the last runs | own | needs its own: the shape of `state.json` (E.12) |
  | `disk` | core (D5, D6) | format, key slots | dependency | `cryptsetup luksFormat`, `luksAddKey`, `luksKillSlot`, `luksDump`, `mkfs.btrfs` |
  | `disk` | core (D5, D6) | the typed confirmation of a format | prior art | GitHub asks for the repository's name to be typed before it is deleted (searched); taken: a typed answer; not: the name (here the size and the model, D6) |
  | `disk` | core (D5, D6) | enroll, adopt, remove | own | needs its own: D5, D6 (5.2) |
  | `send` | core (D9) | the transfer | dependency | btrbk (D1) |
  | `send` | core (D9) | the leftovers of a killed run released, the tool refreshed on the disk, the removed savepoints | own | needs its own: D9, E.16, E.22 |
  | `savepoint` | core (D9) | create, list, remove | dependency | btrbk (D1), `btrfs subvolume delete`, `btrfs filesystem du` |
  | `savepoint` | core (D9) | the labels, the name typed for removal | own | needs its own: 5.9 |
  | `bundle` | supporting | the bundle verified before use | prior art | BagIt, RFC 8493 (searched), `sha256sum -c`; taken: every file against its sum |
  | `progress` | supporting | the steps planned, applied, verified, skipped when done | prior art | Ansible: `ok`, `changed`, `skipped`, a run twice changes nothing (searched); checkpoint and restart (to check, step 2); taken: a step done reports nothing to do |
  | `progress` | supporting | the exchange of a live subvolume | dependency | `mv -T --exchange` (`renameat2(RENAME_EXCHANGE)`) |
  | `progress` | supporting | the continuation after a reboot | dependency | the XDG autostart entry of the desktop |
  | `restore_os` | core (D3) | the image, the version, the layered packages, the kernel arguments | dependency | `rpm-ostree rebase`, `install`, `kargs` |
  | `restore_os` | core (D3) | what differs and what is bound to an installation | own | needs its own: 7.3 |
  | `restore_accounts` | core (ADR-0063) | the accounts merged by name | prior art | Migration Assistant: an account of the same name is renamed or replaced (searched); rsync maps owners by name, root never (searched); taken: the name is the key; not: the question (ADR-0063 merges) |
  | `restore_selinux` | supporting | the local changes of SELinux | dependency | `semanage export`, `semanage import` |
  | `restore_etc` | core (ADR-0042, ADR-0065) | the plan of 7.6: the old diff against the fresh system | own | needs its own: the list (ADR-0042, ADR-0065); its model, the three-way merge of `/etc` by ostree (to check, step 2) |
  | `restore_etc` | core (ADR-0042, ADR-0065) | the files, their attributes, the keys of an INI file | dependency | `ostree admin config-diff`, `tarfile`, `configparser`, `restorecon` |
  | `restore_etc` | core (ADR-0042, ADR-0065) | the secrets hidden in a shown difference | own | needs its own: which keys are secrets (7.6) |
  | `restore_var` | core (ADR-0061, ADR-0063) | the receive of the backup's `var` | dependency | `btrfs send`, `btrfs receive` |
  | `restore_var` | core (ADR-0061, ADR-0063) | the rows of the list copied in from the fresh `var`, the identity | own | needs its own: ADR-0061, ADR-0063; the identity's model, VMware's "moved or copied" (to check, step 2) |
  | `restore_var` | core (ADR-0061, ADR-0063) | the owners mapped by name | prior art | rsync maps owners by name unless `--numeric-ids`, root never (searched); taken: by name; not: the fallback to the number |
  | `restore_after` | core (D3) | the labels of the taken `var`, the Flatpaks of the list | dependency | `restorecon`, `flatpak install` |
  | `restore_after` | core (D3) | the report after a restore | own | needs its own: 7.7 |
  | `restore_disk` | supporting | the backup disk opened read-only | dependency | `cryptsetup open --readonly` |
  | `compare` | core (ADR-0057) | the lines of each kind, under their rule | own | needs its own: ADR-0057 |
  | `compare` | core (ADR-0057) | what differs in a tree | prior art | the quick check of rsync and the attributes of `rsync -a -HAX` (ADR-0071); candidate: `rsync -n -a -HAX --itemize-changes`, in the image |
  | `compare` | core (ADR-0057) | the summary folded by directory | prior art | `git diff --dirstat`, dust (ADR-0067, ADR-0071) |
  | `restore_system` | core (D7, ADR-0042) | the phases, their order, the choice of the backup | own | needs its own: section 7 |
  | `restore_system` | core (D7, ADR-0042) | the check of fstab before the reboot | own | searched: `findmnt --verify` (util-linux, in the image: a source exists, a tag resolves) (searched); candidate: `findmnt --verify` for `UUID=`; it does not check that a `subvol=` exists |
  | `cli` | generic | the parser | dependency | `argparse` |
  | `cli` | generic | the overview, the help and examples of each command | prior art | clig.dev, git, gh, cargo (section 8; not in a record) |
- **Portable part (D8).** `list` and `restore path` run on any Linux with Python 3.9, so the modules they are built from form a group that imports nothing outside it: `errors`, `runner`, `parsers`, `config`, `context`, `text`, `snapshots`, `restore_path`. `config` and `context` belong to it because they only import the group, and because TOML is read (with `tomllib`, Python 3.11) only when a function asks for it: `list` and `restore path` ask only for the pool of the *local* snapshots, so with `--backup-root` they never do (E.17). `test_architecture` checks the imports and that every module parses as Python 3.9.
- **Ask the target, list only meaning** (decided 2026-11-26, user). What the system the tool runs on can tell is asked of it at the time: the image's defaults of `/etc` and what a fresh system writes itself (B6, 7.6), what a fresh `var` has (B7, 7.5), the layout of the subvolumes (2.3), the programs present (the terminal of the continuation, E.21; `ujust` in a hint, E.11). A table in the code holds only what cannot be seen: what a file *means* (an account, a secret, a machine-bound file, a setting the person chose in the installer, a directory worth taking), and which images smartsnap is tested on (`preflight.FLAGSHIPS`, E.5, ADR-0037). An observation chooses the defaults of a plan and the wording of a message, never an action: on a system nobody has tested the plan is still shown and confirmed, and nothing is deleted (D7).
- **Owners of external commands** (architecture review, 2026-11-23). An external command that touches what a top quality attribute depends on is built in one module only, and the others call that module; `test_architecture` finds every list literal that starts with these words and fails when it is outside the owner. **The commands that format, wipe a key slot or delete** (2.1, D6, D7, section 8) are in the table too (2026-11-24): each is built only in the modules named, so a new place that deletes cannot appear without this table being changed; where two modules do it for different reasons, both are named rather than one of them moved (`send` removes from the disk the savepoints that `savepoint remove` removed here, 5.9; `exclude` removes the verified old directory, 5.7; `restore_var` replaces a taken directory inside its own new `var.restored`, never in the live `var`, 7.5). Every call that formats, deletes, snapshots or moves (`luksFormat`, `luksKillSlot`, `luksAddKey`, `mkfs.btrfs`, `btrfs subvolume delete` and `snapshot`, `rm`, `mv -T`) writes `mutating=True` at the call, so a dry run (E.4) skips it whatever path leads there; `test_architecture` checks that too (M7, 2026-11-24). **`restorecon`, `chcon` and `selinuxenabled`** are in it (M10, ADR-0008): the labels of what a restore puts back depend on them, and whether SELinux is enabled is asked in one place, `context.selinux_enabled` (ADR-0006). **`rpm-ostree` and `ostree admin`** are in the table too (2026-11-26, Q25; `ostree admin` and not `ostree`, which is also the name of a check of the preflight): not because one call is dangerous, but so that the dependence on the ostree backend stays in the modules named, which is where the work of another backend goes. Python's own removals (`os.remove`, `shutil.rmtree`) are of smartsnap's own files only (temporary files, old units, a key file of `disk remove`) and are not in it:

  | Command | Owner |
  |---|---|
  | `cryptsetup open` | `target` |
  | `cryptsetup close` | `target` |
  | `umount` | `target` |
  | `cryptsetup luksFormat` | `disk` |
  | `cryptsetup luksKillSlot` | `disk` |
  | `mkfs.btrfs` | `disk` |
  | `btrfs subvolume delete` | `savepoint`, `send` |
  | `rm` | `exclude`, `restore_var` |
  | `rpm-ostree` | `capture`, `preflight`, `restore_os`, `restore_after` |
  | `ostree admin` | `capture`, `restore_etc` |
  | `restorecon` | `restore_path`, `restore_etc`, `restore_after` |
  | `chcon` | `restore_system` |
  | `selinuxenabled` | `context` |
  | `semanage` | `capture`, `restore_selinux` |

- **Readers of outside data are found by their name** (M10, ADR-0011). A function that parses what comes from
  outside the program (the output of a command, a file of the system or of the person, what is on the backup disk
  or the pool) is named `parse_*` or `read_*`, or is a `load*` of a state file; `test_architecture` also finds every
  function that calls `json.loads`, `tarfile.open`, `tomllib` or `configparser`, and fails on one that is neither a
  row of the fuzzer (`tests/fuzz.py`) nor in its `EXEMPT` with the reason. The contract of a reader is that of
  **Errors** below: a result, or an exception of `errors`.
- **Lock.** Commands of the "changes" profile (E.4) hold an `flock` on `/run/lock/smartsnap.lock` while they run, taken after the preflight and skipped in `--dry-run`. The file holds the pid and the command of the holder. A second such command does not wait: it exits 3 and names the one that is running. The kernel releases the lock when the process ends, so there is never a stale lock; child processes do not inherit it. btrbk keeps its own lock. **Decided with `snapshot` (E.12):** the scheduled command waits for the lock up to 10 minutes (profile key `lock_wait`); since D9 that is `send` (E.16) and `savepoint create` (5.9); every other command still refuses at once.
- **Edits of `config.toml`** go through `config_edit.edit_config` (what the file means, and its validation, stay in `config`). The file belongs to the person: smartsnap only appends tables (`[[exclude]]`, `[[target]]`) and inserts the missing keys (`install`), and removes one thing: the `[[target]]` table that `disk remove` names (`remove_target_from_config`: the header and its lines up to the next table header, found by its `luks_uuid`; with not exactly one such table it refuses and leaves the file to the person). It never rewrites other text, and keeps comments and layout. Before writing, the result is parsed and validated; an edit that would make the file invalid is refused and the file stays as it was. The new text replaces the file atomically (temporary file in the same directory, `fsync`, `rename`, `fsync` of the directory; the mode of the old file is kept), so a timer that reads the config at the same moment sees the old or the new file, never half of it. `write_bundle` also syncs the directory after its renames.
- **Errors.** Commands raise the exceptions of `errors`; `main` is the one place that prints them and turns them into exit codes. An `OSError` that no command anticipated is printed as a one-line error with exit 1, and the traceback appears only with `-v`. A command that can stop between two states catches errors at those points itself and says what state the system is in and what to do (`exclude add` after the exchange is the first case; `restore system` will have many). The general form of that, steps with checks and resume markers for T-resume, is designed with `restore system` in M5, from the two examples that exist by then (`exclude add`, `disk enroll`), and not before.

**Split of 2026-11-16.** The first static measurement (E.15) showed three modules doing two jobs each. `config` held both what the file means and how its text is edited: the edits are now `config_edit`. `exclude` held the comparison of two directory trees, which the restore will need too (7.2, "verify each step"): it is now `fstree`, standard library only. `disk` held the inspection of block devices, which `send` needs to find an enrolled disk by its UUID: it is now `blockdev`, together with `luks_devices`, the question "which enrolled disk is connected" that `disk list` asks and `send` will ask. The check that `mv` knows `--exchange` moved from `preflight` to `exclude`: it is not one of the checks of 2.3, and it was the only reason `exclude` imported `preflight`. With `restore system` it moved on to the core (`context`), as the rule above says.
