# M17 step 4: the review of the architecture (2026-11-29)

The skill `architecture-health` 0.2.0 (its plan I7: the lens of the owner of a policy, `policies.py`, shell lines and
constants in `boundaries.py`), one pass over `src/smartsnap/`, with the inventory of this folder as its input
(`inventory.md`, `policies.json`, `spec/data/sources.json`). A report, not a change: what to rewrite is decided after
it (`tasks.md`, step 4).

## 1. Goal and quality attributes (confirmed by the user)

**Goal** (00-core 1, 2.1): back up the working state of a Bazzite system (the person's data, `/etc`, the
applications) and restore it onto a fresh installation from the backup disk alone, which carries the tool.

1. **Data safety**: nothing erased or deleted without the person's word; the previous state stays under a new name
   (D6, D7; ADR-0022; E.10, the owners of the commands that format, wipe or delete).
2. **Recoverability**: the restore works from the disk alone on a fresh system and never leaves it unable to boot;
   the formats on the disk are read by every later version (2.1, ADR-0066; D3; 4.3).
3. **Portability of the restore of paths**: `list` and `restore path` on any Linux with Python 3.9 (D8; E.10).
4. **A visible result**: backups on events, success and failure seen (2.1; 5.6; E.13).
5. **Ready for the other Fedora Atomic Desktops**: the target is asked, Bazzite named only where it means something
   (2.1; ADR-0004, ADR-0007, ADR-0037; E.10).

Constraints: the standard library only, one zipapp (4.3, ADR-0015); Python 3.9 for the portable part, 3.11 for the
rest until ADR-0083; no layered packages; no root on the host. The checks: "a low cost in time and in writes to the
host's SSD" (4.3); the VM tests 10 to 40 minutes (E.20). The intended architecture: E.10, held by
`tests/test_architecture.py` (21 tests, all pass), with 4, 4.3 and the inventory of M17.

## 2. Summary

The structure is sound and checked: no cycles, the stable modules at the bottom (`errors`, `files`, `text`, `ui`),
the orchestrators at the top (`cli`, `restore_system`), every external command that formats, wipes or deletes in its
owner, the formats on the disk frozen by golden files. What is weak is what no module owns: the policies of the whole
program. Of the six findings, four are of that kind (the deletes, the serialization, the time in names, the names of
the files of the bundle), and one is a hand-picked list that its rule does not keep complete (the mutated modules).

## 3. Findings

### F1. The deletes of the standard library are outside the table that guards deletes (medium)

- **Hurts:** data safety.
- **Evidence:** E.10, "Owners of external commands": "each is built only in the modules named, so a new place that
  deletes cannot appear without this table being changed". `policies.py`: `delete: 7 calls` in five modules,
  `capture:290,303 shutil.rmtree`, `disk:338 os.remove`, `install:374,377 os.remove`, `progress:254 os.remove`,
  `files:51 os.unlink`; `test_external_commands_are_built_only_by_their_owner` reads list literals of commands only.
- **Why it matters:** each of the five is reasonable today (its own temporary files, the key file that `disk remove`
  names, units no longer generated); the rule promises that a sixth cannot appear unseen, and it can.
- **Proposal:** the deletes of the standard library become rows of the same table (`os.remove`, `os.unlink`,
  `os.rmdir`, `shutil.rmtree` by owner), checked by the AST as the commands are.

### F2. The list of mutated modules says "the owners of E.10" and is not (medium)

- **Hurts:** data safety (whether the tests would notice a wrong change of the code that guards the data).
- **Evidence:** E.15:45, "the modules that are mutated are those that data safety depends on (2.1; the owners of
  E.10: `disk`, `target`, `send`, `savepoint`, `exclude`, `restore_system`, `restore_var`, `progress`)";
  `pyproject.toml` `only_mutate`, the same eight; `tests/test_measure.py::MutatedModules` checks that the two lists
  are equal, not that they are the owners. The table of E.10 names also `restore_etc`, `capture`, `restore_os`,
  `restore_after`, `restore_path`, `restore_selinux`, `preflight`, `context`; the deletes of F1 add `files` and
  `install`; `restore_accounts` writes the account files of `/etc` of the restored system and puts the old ones
  aside (`restore_accounts.py:212-219`, through `files.atomic_write`).
- **Why it matters:** the modules that change `/etc` and the accounts of the restored system and that replace every
  file atomically (`files.atomic_write`) are where a wrong change does the most harm, and no mutant is made there.
- **Proposal:** derive the list from the rule (the owners of the destructive rows of E.10, and of F1's rows) and test
  that, or write the reason for each module left out; the cost of a run of mutants (4.3) decides which.

### F3. The names of the files of the bundle are written twice, and a reader takes absence for an older bundle (medium)

- **Hurts:** recoverability.
- **Evidence:** `boundaries.py`, "constants written again as literals": `'differences.json' target:113;
  capture:219, compare:350,351, differences:243`, `'usr-etc-sums.json' restore_etc:34; capture:174`,
  `'selinux-local.txt' restore_selinux:19; capture:191`. The readers: `restore_selinux.py:24` "none when the bundle
  has no export (SELinux off, or an older bundle)", `restore_etc.py:366` `if bundle.has(DEFAULT_SUMS)` else the
  handling of a bundle before M13, `compare.py:350` the same. The golden test reads `etc.tar` through `read_tar` and
  the bundle through `open_bundle` (`tests/test_disk_format.py:123-134`), not these three files.
- **Why it matters:** the golden files freeze what the writer writes; a name changed on the side of a reader is not
  caught, and the restore then runs as for an older bundle: the local SELinux changes are not brought back, every
  file of `/etc` over a default is flagged, the list of differences comes from the rules of format 1. Nothing fails.
- **Proposal:** one constant per file of the bundle, imported by the writer and the readers (the bundle is already a
  module, `bundle`); and the golden test reads each file of the bundle through its reader.

### F4. One question of the disk, three matching rules (medium)

- **Hurts:** recoverability.
- **Evidence:** `boundaries.py`: `findmnt` in nine modules. "Which device is the disk mounted at the backup root"
  is asked in `restore_disk.py:53` (`--target`, the `[subvolume]` suffix stripped), in `restore_after.py:165` (`-M`,
  not stripped, then `lsblk` of that source, its failure caught as "<device>") and, for other mount points, in
  `blockdev.py:60` (`-M`, stripped). `restore_after` imports `blockdev`, not `restore_disk`.
- **Why it matters:** the same fact is found in two places of the restore by two rules; with a backup root that is
  not itself a mount point, or a mount of a subvolume, one finds the device and the other prints a placeholder in the
  commands it gives the person to run by hand (step C4).
- **Proposal:** one function for "the source and the LUKS device of the file system holding a path" in `blockdev`,
  which both call.

### F5. The serialization of the program's own files has no owner, and a frozen format departs from 4.3 (medium)

- **Hurts:** recoverability (the formats on the disk), and the cost of every planned change of a file.
- **Evidence:** `policies.py`, `serialize: 14 calls, 4 variants` in 12 modules: `indent=2, sort_keys=True` (8),
  `indent=1, sort_keys=True` (`compare`, `progress`, `restore_etc`), `indent=2, ensure_ascii=False` without
  `sort_keys` (`savepoint:39`); the field of the version is `version` in `state.json` and `savepoints.json` and
  `format` in the marker, the bundle and the state of a restore (`policies.json`). 4.3 "Formats" (ADR-0079): "JSON,
  indented, keys sorted". `savepoints.json` is a golden file of format 1 (`tests/fixtures/disk-format-1`), frozen by
  ADR-0034, and 4.3's zone of the disk formats allows a change only as a new field or a new number.
- **Why it matters:** the one owner that ADR-0079 needs (`inventory.md`, "The data the program keeps") cannot
  write `savepoints.json` with sorted keys without changing format 1; 4.3 does not say which of its two rules wins.
- **Proposal:** the module of storage of `inventory.md`, with the canonical options of ADR-0079, `allow_nan=False`
  and one field `format`; 4.3 says that a format frozen on the disk keeps its bytes until its next number (so
  `savepoints.json` stays as it is in format 1, and the module takes its options per format).

### F6. The time in names and files has no rule and no owner, and two clocks (medium)

- **Hurts:** data safety (D7: the previous state is found under a new name), and the planned M15.
- **Evidence:** `policies.py`, `time format: 27 calls, 9 variants` in 14 modules: `%Y%m%dT%H%M%S` (the suffix of a
  name put aside) in `exclude`, `progress`, `restore_accounts`, `restore_etc`, `restore_path`, `restore_system`,
  `restore_var`; `%Y-%m-%dT%H:%M:%SZ` (the stored time) in `capture`, `progress`, `restore_system`, `snapshot`,
  `target`, read by `check:27`; `%Y-%m-%d %H:%M` for a person in four modules. `cli.py:361`: `now` is UTC; E.22:55
  tells the person "<time> is the local time of the snapshot" (btrbk names, `parsers.py:347`); E.17:14 writes
  `before-restore.<YYYYMMDDTHHMMSS>` with no clock.
- **Why it matters:** at UTC+3 a restore at 15:00 puts the old `home` aside as `….before-restore.20261129T120000`
  next to snapshots named `home.20261129T1500`; and M15 (10.7), which undoes a restore that does not boot, must find
  the names every step put aside, written by seven copies of one format.
- **Proposal:** a rule in the spec (which clock and which format for each of the three uses), one owner of the
  three formats (beside `snapshot.stamp`), and the suffix in local time with its zone, or in UTC with `Z`.

## 4. Questions

- The streams of the output (section 8: questions and messages to stderr, the plan to stdout) have no owner: 131
  `print` to stdout in 19 modules, 9 to stderr (`policies.json`); not judged here, the natural place is M16.
- Five functions at the project's limit D (`tools/lint.sh`): `exclude.plan_exclude` (29), `execute_exclude` (24),
  `open_files_under` (22), `config.validate_config` (23, rewritten by ADR-0083), `restore_etc.decide` (22). Not read;
  an earlier review withdrew a finding of bloat on `exclude` after reading it.
- `btrfs` in eight modules and `mv` in six (`boundaries.py`) were not read; the destructive ones are in the owners
  table and `test_a_call_that_formats_deletes_or_moves_says_it_changes_the_system`.
- Change coupling without an import: `check` and `install` (4 of 4 commits), `capture` and `config` (5 of 6); the
  history is too short to build on (Limits).
- The tests write `/var/lib/smartsnap/state.json` (six files) and `/etc/smartsnap/config.toml` (five files) as
  literals rather than the constants of the code (`boundaries.py` on `tests/`); ADR-0083 renames the second.

## 5. Change scenarios

1. **The configuration as an inner JSON file (ADR-0083).** `config` (the reader, in the portable part), `config_edit`
   (goes), `install`, `disk`, `exclude` (its writers), `render` and a new `config set` in `cli` (apply), `send`
   (copies it to the disk), `restore_system` (reads the old machine's from the disk, E.21). The writes already go
   through one module, so the change stays inside its boundary; the hand edit that takes effect only after `install`
   is the defect it removes. **Missing from the plan:** the configuration on the disk is part of the layout of 4.2,
   one of 4.3's formats on the disk "read later by a newer version"; ADR-0083 refuses a disk without `config.json`.
   It needs an allowance like ADR-0059's for the bundle in M13, or a new number of the layout.
2. **M15, the receiving system keeps booting.** `restore_system`, `progress` (resume and state), `restore_os`,
   `restore_after`, and every step that puts a state aside (`restore_etc`, `restore_var`, `restore_accounts`). The
   plan decides the mechanism by an experiment in the VM first, which is sound; F6 makes its undo costlier.
3. **M12, a real restore of the working machine.** The formats on the disk and the bundle: F3 is the path by which a
   restore could run as for an older bundle and say nothing.
4. **The other flagships (M11 steps 2 and 5).** `rpm-ostree` in `capture`, `preflight`, `restore_os`, and
   `restore_after`, `ostree` in `capture` and `restore_etc`, as the owners table names them; the change stays where
   E.10 put it.

## 6. Keep

- The owners table of E.10 and its tests: `cryptsetup`, `mkfs.btrfs` and `luksKillSlot` have one owner each and do
  not appear among the boundaries used by two modules.
- The golden files of format 1 and the test that the writer and the reader use one format number
  (`tests/test_disk_format.py`).
- The readers of outside data found by name and kept complete by a test (`test_every_reader_has_a_row_or_a_reason`):
  a list a machine keeps complete, unlike F2's.
- One owner where the project wrote one down: processes (`runner`), the clock (`cli`), `sys.exit` (`__main__`), the
  atomic write of a file (`files`), the lock (`lock`): `policies.py` finds each in one module.
- No cycles, the dependencies toward the stable core.

## 7. Rules worth making executable

Each fails on a new copy, not on a new module that follows it:

- `sys.exit` only in `__main__`; `datetime.now` and `time.time` only in `cli`; `fcntl` only in `lock`.
- The deletes of the standard library only in their owners (F1).
- `json.dump(s)` only in the owner of storage and in the printers of `--json` (F5, once the owner exists).
- `sys.stdin` only in `ui`, `target` (the passphrase) and `disk` (the phrase of E.14).
- No literal equal to a name of a file of the bundle outside the module that defines it (F3); `boundaries.py`'s
  list of constants written again is the check.
- The mutated modules contain the owners of the destructive rows of E.10 (F2).

## 8. Limits

- The history: 75 commits over 15 days; co-change is weak evidence, its pairs were not walked.
- Not seen by the scripts: commands built at run time, calls through `getattr` or a variable, the callers of the
  project's own wrappers (`files.atomic_write` is counted once, not its callers).
- Not analysed: the shell scripts (shellcheck covers `tools/*.sh`, `tools/hooks/*`, `vmtests/*.sh`), the rendered
  units and udev rules, the boundaries of the development zone (scanned, not judged).
- About eleven files were read in part. The streams of output were counted, not judged.
- The harness showed the text of the skill as of 0.1.0 when it was invoked again; the pass followed its file on
  disk, 0.2.0.
