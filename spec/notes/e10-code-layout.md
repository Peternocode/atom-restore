### E.10 Code layout (decided 2026-11-15, during M2)

The single file had reached 1600 lines with about a third of the commands written, 440 of them for `exclude` alone. It is now a package that is still delivered as one file.

- **Source and delivery.** `src/smartsnap/` is the source. `tools/build.py` packs the `.py` files into `build/atom-restore`, a zipapp (`#!/usr/bin/env python3` followed by a zip archive). That one file is what `install` copies to `/usr/local/bin/atom-restore` and what goes into `atom-restore/` on the backup disk. The build is reproducible: sorted entries with a fixed timestamp, so the same source gives the same bytes. The archive names its build in `build.json` (ADR-0143): the commit of the sources, its date (not the time of the build) and whether `src/` or `tools/build.py` differ from it; `--version` prints it, and says `build unknown` without it. No bytecode goes into the archive, and none is written when it runs. `./atom-restore` in the checkout is a development launcher that runs `src/` in place and writes no bytecode (under `sudo` that bytecode would be owned by root). Reading the delivered file without the tool: `unzip -l atom-restore`, `unzip -p atom-restore atom-restore/exclude.py`.
- **The name of the program** (M20, ADR-0096) is written in one place of the code, `NAME` in `src/smartsnap/__init__.py`, beside `__version__`. Every name shown to a person (the command, the help, the messages, the titles of the notifications) and every name written on a system or a disk (paths, units, labels, mappings, keys and texts of the files) is built from it; in a string it is an f-string `{NAME}`, one literal, so that a `%` format still applies to the whole text. What no person sees does not carry the name: the identifiers, and the docstrings and comments of the program and of `tools/build.py`, which say "the program" or name a command without it; the variables of the development tools (`VMTEST_BASE`, `VMTEST_DIR`, `DEV_VENV`) and the data of the VM tests (`org.example.Hello`, the names `vmtest-*`) do not carry it either. The package directory `src/smartsnap/` and so its import name stay: they are internal and may differ from `NAME`, so `tools/build.py` takes the package and the output name from the package itself. `test_architecture` fails on the name in a string, a docstring or a comment of the program or of `tools/build.py` outside that one line, and finds a planted one.
- **Renaming the program** (ADR-0096): a clean break, so nothing reads the old names and nothing is migrated; it is done while no system and no backup disk that matters carries them. A system with an old build keeps its binary, units, udev rule, configuration and state until the person removes them, and its backup disk is not known to the new build.
  1. Change `NAME`, and rename the development launcher `./atom-restore`, which is the command run from a checkout.
  2. Replace the old name where it means the program in `tests/`, `vmtests/`, `tools/`, `pyproject.toml`, `CLAUDE.md` and the spec: their literals are expected values (E.15). **Not the package's name** (`src/smartsnap`, `import smartsnap`, `from smartsnap…`, `atom-restore.<module>` as in the names of the mutants), so no blind replacement. **Not the history**: `history/`, `smart-snap-report.en.md`, the accepted records of `adr/`. The paths of the development machine (`~/VMs/smartsnap`, `~/.venvs/smartsnap-dev`) may stay; `tools/vm.py`'s `LUKS_PASSPHRASE` is what the base VMs were installed with and stays until they are installed again.
  3. Record again what is recorded, not replaced in its text: the disk formats (`tests/fixtures/disk-format-*`) and the records of the systems (`tools/environment.py record`, E.5). The golden files are frozen from the commit that sets the new `NAME` (ADR-0098).
  4. Run every VM test (E.20).
- **Modules and what each may use:**

  | Module | Content | Uses |
  |---|---|---|
  | `errors` | exit codes, exception classes | — |
  | `runner` | `Runner`, `CommandResult`, `tail`; a command that is a long step names it (`what=`, ADR-0115) | errors, activity, text |
  | `activity` | what a step whose length grows with the person's data shows while it runs: a line on a terminal after a second, a line at its end (ADR-0115) | text |
  | `parsers` | parsers of command output and system files | errors |
  | `files` | `atomic_write`, `fsync_dir`, `built_file` (the single file this run was started from) | — |
  | `store` | the program's own files as JSON: the one serialization of 4.3 "Formats" (ADR-0079, ADR-0084) | — |
  | `config` | `Config` and its tables, loading, validation, writing through the model (ADR-0083) | errors, files, store |
  | `context` | `Host` (file access with an injectable root), `Context`, `resolve_user`, `pool_usage`, `unit_enabled`, the subvolume questions (`is_subvolume`, `subvolume_info`), `mv_has_exchange`, `selinux_enabled`, the system's device and the pool's fstab line (E.5), `shortage`, the one reading of the free space against a need, with the reserve (ADR-0129) | errors, runner, config, parsers, text |
  | `lock` | the atom-restore lock, and the line that says a wait for it (ADR-0115) | errors, text |
  | `ui` | the questions of section 8: `terminal_line`, `yes_no`, `confirm`, the template `choose` | — |
  | `text` | text for people: `human_size`, the one format of sizes, `columns`, the one way of aligning a table (ADR-0069), `warn`, the one way of a warning, on stderr (ADR-0095), and the only formats of a time: stored (UTC, `Z`), in a name put aside (local with its offset), shown to a person (ADR-0086), and `duration`, how long a step took | — |
  | `fstree` | comparing two directory trees (E.9; B7 uses it too), the size of a tree as `du -sx` counts it (`allocated`, E.23), and the walk on one device both use (`walk_device`) | — |
  | `transfer` | the progress of a long transfer of `btrfs receive`, read beside the stream from `/proc` (ADR-0093) | text |
  | `preflight` | the checks of 2.3, and `pool_mount_problem` on its own (E.5) | core |
  | `differences` | the list of differences: the rules of the program, the exclusions, the nested subvolumes, their sizes, the text people read and `atom-restore differences` (E.23) | core, bundle, fstree, render, snapshots |
  | `capture` | 5.4 | core, bundle, differences |
  | `blackbox` | the black box of `restore system`: a copy of the history of the run on a volume that is not the system's, by label or by path (7.2, ADR-0117, ADR-0126) | core |
  | `blockdev` | block devices: `lsblk` entries, the disks the system stands on, the connected LUKS disks (E.14) | core |
  | `render` | generated files (E.8) | config, parsers |
  | `exclude` | 5.7 | core, fstree, ui |
  | `install` | 5.2, E.11 | core, capture, differences, fstree, preflight, render, ui |
  | `state` | `state.json` (E.12) | files, store |
  | `home_manifest` | the manifest of `home` by standard tools (`RECIPE`), made at each savepoint and put on the disk by `send`: the check of a restore without the tool (5.9, E.22, ADR-0088) | core |
  | `snapshot` | taking a snapshot: capture, then btrbk on one group; used by `send` and `savepoint` (5.3, D9, E.12) | core, capture, render, state |
  | `notify` | 5.6, E.13 | core, render |
  | `check` | 5.6, E.13 | core, exclude, render, state |
  | `target` | the layout of a backup disk, its marker, its passphrase, and opening and mounting it (4.2, E.14, E.16) | core, render |
  | `snapshots` | `list`, finding and choosing snapshots (6, E.17) | core |
  | `restore_path` | `restore path` (6, E.17) | core, snapshots |
  | `history` | the history of commands (ADR-0146, ADR-0147) | core, blackbox, context, text |
  | `status` | `status` (5.6, E.17) | core, blackbox, blockdev, render, snapshots, state, ui |
  | `disk` | 5.2, E.14 | core, blockdev, render, state, target, ui |
  | `settings` | `config list` and `config set` (5.1, 8, ADR-0083) | core, blackbox, install, render |
  | `send` | 5.5, E.16 | core, blockdev, bundle, differences, home_manifest, notify, render, snapshot, snapshots, state, target, transfer, ui, history |
  | `savepoint` | `savepoint create`, `list`, `remove` (5.9, E.18) | core, blockdev, home_manifest, render, snapshot, snapshots, state, ui |
  | `bundle` | reading and verifying a capture bundle inside a `home` snapshot (E.2, E.21) | core |
  | `progress` | the state of `restore system`, its steps, the exchange of a live subvolume with its restored copy, and the template of section 8 for its resumable steps (7.2, E.21) | core, blackbox, ui, history |
  | `receive` | the program's own unfinished receive of `restore system`: recorded before it begins, measured, and deleted or moved aside before the next one (ADR-0129) | core, progress |
  | `continuation` | the reboots of `restore system`, the autostart that continues it after the login, and the line it says then (7.2, E.21) | core, progress, history |
  | `restore_home` | phase B of `restore system`, the steps of `home`: B1, B2, B4, B5 (7.4, E.21) | core, bundle, progress, receive, snapshots, transfer |
  | `restore_gate` | the one gate of `restore system` that wants a yes, and the terminal held open after a run (ADR-0132) | core, progress, ui |
  | `restore_os` | phase A of `restore system`, the operating system (7.3, E.21) | core, bundle, continuation, differences, progress |
  | `restore_abandon` | `restore system --abandon`: ends a restore that will not be continued (7.2, ADR-0119) | core, continuation, progress, wayback |
  | `restore_accounts` | step B6 of `restore system`, the accounts merged by name (7.6, ADR-0063) | core, differences, progress |
  | `restore_selinux` | step B6 of `restore system`, the local changes of SELinux (7.6) | core, bundle, progress |
  | `restore_etc` | step B6 of `restore system`, transferring `/etc` (7.6, E.21) | core, bundle, capture, differences, progress, restore_accounts |
  | `restore_after` | phase C of `restore system`, after the reboot B9 (7.7, E.21) | core, blockdev, bundle, progress, restore_var, ui |
  | `restore_var` | step B7 of `restore system`, the directories taken from `var` (7.5, E.21) | core, bundle, capture, differences, fstree, progress, receive, transfer |
  | `restore_disk` | the backup disk of `restore system`: `--device` opens it read-only, the LUKS UUID that names it after a reboot (7.1, E.21) | core, blockdev, target |
  | `compare` | the whole difference between a backup and the system it is restored onto, its summary and its file (7.8, ADR-0071) | core, bundle, differences, restore_etc, restore_os |
  | `wayback` | the way back of a restore: the pinned copy of the booted deployment before the first write (A0), how to return, the check of the outcome (C6) (7.2, ADR-0106, ADR-0108) | core, continuation, progress, restore_os |
  | `restore_system` | `restore system` (7, E.21): the command, the pool, the choice of the backup, the order of the phases | core, bundle, compare, continuation, preflight, progress, receive, render, restore_abandon, restore_accounts, restore_after, restore_disk, restore_etc, restore_gate, restore_home, restore_os, restore_selinux, restore_var, snapshots, ui, wayback |
  | `cli` | the parser, the command table, `main` | everything |

  "Core" is `errors`, `runner`, `parsers`, `files`, `store`, `config`, `context`, `text`, `activity`. A command lives in its own module, which holds both the logic and its `cmd_*` handler (normal output is printed there). A module of one command may use another when the spec composes them (`send` and `savepoint` run `capture` through `snapshot`). A helper that two commands need moves into the core when the second one appears, not before (for example `is_subvolume` and `mv_has_exchange`, first in `exclude`, in `context` since `restore system`). Processes are started only by `runner`, the one module that imports `subprocess`; every import is the standard library or the package itself (the program's zone, 4.3). `test_architecture` checks both.
- **The source of each module** (M17, ADR-0076): `spec/data/sources.json`, one entry per module with its **why**
  (`core` and the decisions of the user it carries, `supporting`, `generic`) and **how** each part is made
  (`dependency`, `prior art`, `own`), its source, and a `candidate` where a dependency or model was found and not
  taken (the sign, ADR-0075); the axes are ADR-0074, the form of the file ADR-0079. `test_architecture` reads it:
  every module has its entry, the values are of those lists, `core` names a decision of the user, no part or source
  is empty, an `own` part says whether it was searched or why it needs its own.
  The same file holds, under `decisions`, the source of each decision of the spec that is not a record (the D of
  section 1, and the older decisions the plan names), one value of why and of how each; every D has its entry. A
  record carries its values in its section of prior art (ADR-0077).
- **Portable part (D8).** `list` and `restore path` run on any Linux with Python 3.9, so the modules they are built from form a group that imports nothing outside it: `errors`, `runner`, `parsers`, `files`, `store`, `config`, `context`, `text`, `activity`, `snapshots`, `restore_path`. `config` and `context` belong to it because they only import the group, and `config` reads JSON (ADR-0083); `list` and `restore path` ask it only for the pool of the *local* snapshots, so with `--backup-root` they never do (E.17). `test_architecture` checks the imports and that every module parses as Python 3.9.
- **Ask the target, list only meaning** (decided 2026-11-26, user). What the system the tool runs on can tell is asked of it at the time: the image's defaults of `/etc` and what a fresh system writes itself (B6, 7.6), what a fresh `var` has (B7, 7.5), the layout of the subvolumes (2.3), the programs present (the terminal of the continuation, E.21; `ujust` in a hint, E.11). A table in the code holds only what cannot be seen: what a file *means* (an account, a secret, a machine-bound file, a setting the person chose in the installer, a directory worth taking), and which images atom-restore is tested on (`preflight.FLAGSHIPS`, E.5, ADR-0037). An observation chooses the defaults of a plan and the wording of a message, never an action: on a system nobody has tested the plan is still shown and confirmed, and nothing is deleted (D7).
- **Owners of external commands** (architecture review, 2026-11-23). An external command that touches what a top quality attribute depends on is built in one module only, and the others call that module; `test_architecture` finds every list literal that starts with these words and fails when it is outside the owner. **The commands that format, wipe a key slot or delete** (2.1, D6, D7, section 8) are in the table too (2026-11-24): each is built only in the modules named, so a new place that deletes cannot appear without this table being changed; where two modules do it for different reasons, both are named rather than one of them moved (`send` removes from the disk the savepoints that `savepoint remove` removed here, 5.9; `exclude` removes the verified old directory, 5.7; `restore_var` replaces a taken directory inside its own new `var.restored`, never in the live `var`, 7.5; `receive` deletes this restore's own unfinished receive, named in the plan, ADR-0129). Every call that formats, deletes, snapshots or moves (`luksFormat`, `luksKillSlot`, `luksAddKey`, `mkfs.btrfs`, `btrfs subvolume delete` and `snapshot`, `rm`, `mv -T`) writes `mutating=True` at the call, so a dry run (E.4) skips it whatever path leads there; `test_architecture` checks that too (M7, 2026-11-24). **`restorecon`, `chcon` and `selinuxenabled`** are in it (M10, ADR-0008): the labels of what a restore puts back depend on them, and whether SELinux is enabled is asked in one place, `context.selinux_enabled` (ADR-0006). **`rpm-ostree` and `ostree admin`** are in the table too (2026-11-26, Q25; `ostree admin` and not `ostree`, which is also the name of a check of the preflight): not because one call is dangerous, but so that the dependence on the ostree backend stays in the modules named, which is where the work of another backend goes. Python's own removals (`os.remove`, `shutil.rmtree`) are of atom-restore's own files only (temporary files, old units, a key file of `disk remove`) and are not in it:

  | Command | Owner |
  |---|---|
  | `logger` | `history` |
  | `cryptsetup open` | `target` |
  | `cryptsetup close` | `target` |
  | `umount` | `target`, `blackbox` |
  | `cryptsetup luksFormat` | `disk` |
  | `cryptsetup luksKillSlot` | `disk` |
  | `mkfs.btrfs` | `disk` |
  | `btrfs subvolume delete` | `receive`, `savepoint`, `send` |
  | `rm` | `exclude`, `restore_var` |
  | `rpm-ostree` | `capture`, `preflight`, `restore_os`, `restore_after` |
  | `ostree admin` | `capture`, `restore_etc`, `wayback` |
  | `restorecon` | `restore_path`, `restore_etc`, `restore_after` |
  | `chcon` | `restore_home` |
  | `selinuxenabled` | `context` |
  | `semanage` | `capture`, `restore_selinux` |
  | `du -sb` | `context` |

- **Owners of the policies** (ADR-0084): a decision that holds for the whole program and is not a module (processes only in `runner`, no TOML, where Bazzite may be named, the deletes of the standard library) is a row of `spec/data/policies.json` with its owners and exceptions, each with why; `test_architecture::Policies` reads it. The commands that have owners are the table above.
- **Readers of outside data are found by their name** (M10, ADR-0011). A function that parses what comes from
  outside the program (the output of a command, a file of the system or of the person, what is on the backup disk
  or the pool) is named `parse_*` or `read_*`, or is a `load*` of a state file; `test_architecture` also finds every
  function that calls `json.loads`, `tarfile.open` or `configparser`, and fails on one that is neither a
  row of the fuzzer (`tests/fuzz.py`) nor in its `EXEMPT` with the reason. The contract of a reader is that of
  **Errors** below: a result, or an exception of `errors`.
- **Lock.** Commands of the "changes" profile (E.4) hold an `flock` on `/run/lock/atom-restore.lock` while they run, taken after the preflight and skipped in `--dry-run`. The file holds the pid and the command of the holder. A second such command does not wait: it exits 3 and names the one that is running. The kernel releases the lock when the process ends, so there is never a stale lock; child processes do not inherit it. btrbk keeps its own lock. **Decided with `snapshot` (E.12):** the scheduled command waits for the lock up to 10 minutes (profile key `lock_wait`); since D9 that is `send` (E.16) and `savepoint create` (5.9); every other command still refuses at once.
- **Writes of `config.json`** (ADR-0083): only commands write it, through the model of `config` (`save_config`, `update_config`): `install` (the user if the file names none; every other value stays), `disk enroll` and `disk adopt` (a target), `disk remove` (its target), `exclude add` (an exclusion), `config set` (one value of `mirror` or `check`). The file is written whole from the model, with every key and the field `format` (ADR-0079, `store`), after the validation that every reader does: a change that would make it invalid is refused and the file stays as it was. It replaces the file atomically (`files.atomic_write`), so a timer that reads it at the same moment sees the old or the new file, never half of it. `write_bundle` also syncs the directory after its renames.
- **Errors.** Commands raise the exceptions of `errors`; `main` is the one place that prints them and turns them into exit codes. An `OSError` that no command anticipated is printed as a one-line error with exit 1, and the traceback appears only with `-v`. A command that can stop between two states catches errors at those points itself and says what state the system is in and what to do (`exclude add` after the exchange is the first case; `restore system` will have many). The general form of that, steps with checks and resume markers for T-resume, is designed with `restore system` in M5, from the two examples that exist by then (`exclude add`, `disk enroll`), and not before.

**Split of 2026-11-16.** The first static measurement (E.15) showed three modules doing two jobs each. `config` held both what the file means and how its text is edited: the edits were `config_edit` until the file became JSON written through the model (ADR-0083). `exclude` held the comparison of two directory trees, which the restore will need too (7.2, "verify each step"): it is now `fstree`, standard library only. `disk` held the inspection of block devices, which `send` needs to find an enrolled disk by its UUID: it is now `blockdev`, together with `luks_devices`, the question "which enrolled disk is connected" that `disk list` asks and `send` will ask. The check that `mv` knows `--exchange` moved from `preflight` to `exclude`: it is not one of the checks of 2.3, and it was the only reason `exclude` imported `preflight`. With `restore system` it moved on to the core (`context`), as the rule above says.
