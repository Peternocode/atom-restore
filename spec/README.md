# atom-restore specification: index

The specification is the only source of decisions (CLAUDE.md). It is split into files by **when you need to read
it**; the section numbers (`7.6`, `E.10`, `Q13`) are the same as before the split and stay stable, so every
reference in the code, the tests and the commit history still points to one place.

Old versions of the spec are not in the tree: they were kept in `archive/` from
commit `7255a13` and are read with `git show 7255a13:archive/<path>` (`git ls-tree -r --name-only 7255a13 archive`
lists them).

**Outside the spec:** `history/plan.md` holds what was taken out of `10-plan.md` (the chronicles of the milestones,
the steps of M10, the full text of the closed questions); read it only when the question is how something went.

**A change in progress:** `changes/<name>/` holds one milestone kept as a folder (ADR-0048, ADR-0058): `proposal.md`
(why), `tasks.md` (the steps and their state), `delta/` (the new text of the sections it rewrites, until their code
is written). It is not part of the spec: read it when working on that milestone; 10 points to it.

**Read at the start of every session:** `00-core.md` and `10-plan.md`. Then read the files that the current
step touches (the "read when" column). Nothing else needs to be read in full.

| File | Sections | Read when | Read by a test |
|---|---|---|---|
| `00-core.md` | 1 Summary and the decisions D, 2 Scope, 3 Facts, 4 Architecture and paths | always | `test_architecture.py`: the decisions D of 1 |
| `10-plan.md` | 10 Milestones, where to start, the steps of M10 to M14; 11 Open questions, a pointer to `data/questions.json` | always: what is done, what is next | |
| `05-backup.md` | 5 Backup: configuration, install and enroll, btrbk config, capture, units, notifications, exclusions, retained data, savepoints | working on `install`, `disk`, `capture`, `savepoint`, `send`, `check`, `exclude` | |
| `06-restore.md` | 6 Restoring a path, 7 Restoring a system (phases A–C, `var`, `/etc`) | working on `list`, `restore path`, `restore system` | `test_spec.py`: the step tables of 7 |
| `08-cli.md` | 8 Command-line contract: commands, exit codes, constraints | adding or changing a command or option | `test_spec.py`: commands, options, exit codes |
| `09-testing.md` | 9 Testing levels and the named tests T-* | writing an integration or VM test | `test_spec.py`: the table of T-* |
| `appendices.md` | A Development machine, B Decision log before ADR-0001, C Related tools, D Sources | looking for why something was decided | |
| `DECISIONS.md` | Index of the decision log `adr/` (ADR-0001): why, who decided, what was rejected | looking for why something was decided, or recording a decision | `test_decisions.py`: the index against the records |
| `data/` | the project's own data, JSON (ADR-0079): `sources.json` (E.10), `questions.json` (the questions of 11) | working on what E.10 names, or on a question | `test_architecture.py`, `test_spec.py` (the numbers of the questions) |
| `notes/` | E Implementation notes, one file per note (below) | working on the module the note describes | below |

"Read by a test": the test takes its expected values from that section, so the section and the code cannot
disagree (E.15). Every file is also read by `test_spec.py` for rules 3 and 6 below (the index, the headings,
the references). `test_spec.py` fails when a test reads a section that this column does not name.

## Implementation notes (`notes/`)

Details that were fixed while writing the code. Where a note and the code differ, the code is authoritative
for the exact text; the notes explain why.

| File | Note | Module or topic | Read by a test |
|---|---|---|---|
| `e01-capture.md` | E.1 Capture bundle | `capture` | |
| `e02-schemas.md` | E.2 Schemas of the bundle (format 1) | `manifest.json`, `image.json`, `machine.json`, `subvolumes.json` | |
| `e03-configuration.md` | E.3 Configuration | `config` | |
| `e04-command-line.md` | E.4 Command line | `cli`, `runner` | |
| `e05-preflight.md` | E.5 Preflight, what the program needs of a system | `preflight`, `tools/environment.py` | `test_environment.py`: the needs against each recorded system |
| `e06-tests-fixtures.md` | E.6 Tests and fixtures | `tests/fixtures` | |
| `e07-config-diff.md` | E.7 Findings from the recorded `config-diff` | restore of `/etc` (7.6) | |
| `e08-generated-files.md` | E.8 Generated files | `render` | `test_spec.py`: every file, byte for byte |
| `e09-exclude.md` | E.9 `exclude` | `exclude` | |
| `e10-code-layout.md` | E.10 Code layout, module table | all modules | `test_architecture.py`: the module table, the sources of the modules, the owners of commands; `test_measure.py`: the owners of the destructive commands |
| `e11-install.md` | E.11 `install` | `install` | |
| `e12-snapshot-state.md` | E.12 `snapshot`, `state.json`, waiting for the lock | `snapshot`, `state`, `lock` | |
| `e13-notify-check.md` | E.13 `notify` and `check` | `notify`, `check` | |
| `e14-disk.md` | E.14 `disk enroll` and `disk list` | `disk` | |
| `e15-test-layout.md` | E.15 Test layout | `tests/` | `test_measure.py`: the modules of mutation testing |
| `e16-send.md` | E.16 `send` and the backup target (the host test T-plug, T-foreign is written there) | `send`, `target` | |
| `e17-m3-commands.md` | E.17 `list`, `restore path`, `status` (M3) | `snapshots`, `restore_path`, `status` | |
| `e18-savepoints.md` | E.18 Savepoints and the move to the mirror (M3.5) | `savepoint`, `snapshot` | |
| `e19-vm-harness.md` | E.19 VM harness (M4) | `tools/vm.py`, level-2 tests | |
| `e20-vm-scenarios.md` | E.20 VM scenarios and test data (M5) | source and target VMs, data set and manifest of T-full | |
| `e21-restore-system.md` | E.21 `restore system` (M5) | `bundle`, `progress`, `restore_system` | |
| `e22-disk-readme.md` | E.22 README on the backup disk (M6) | `target.readme_text`, `disk enroll`, `send` | `test_spec.py`: `README.txt`, byte for byte |
| `e23-differences.md` | E.23 The list of differences (M13) | `differences` | `test_differences.py`: the rules of the program |

## Rules for editing

1. **One decision, one place.** A fact is written in the file where it belongs and other files refer to it by
   section number (`see 7.6`), not by copying the text. A copy is a second decision that will drift.
2. **Section numbers are stable.** Never renumber; a new note takes the next free `E.n` and a new file.
3. **A new file is added to the tables above in the same change.** `test_spec.py` fails when the index and the
   files disagree, and when the same heading appears in two files.
4. **Finding a section:** `grep -rn "^### 7.6" spec/` gives the file and the line; `Read` with `offset` and
   `limit` reads just that section.
5. Details fixed during implementation (unit file text, JSON schemas, wording) go into `notes/`, as before.
6. **Name code by the module that defines it** (`context.mv_has_exchange`, not a module that imports it), and
   refer to the spec from code by section number (`E.16`, `7.6`, `Q22`). `test_spec.py` fails on a name or a
   section that does not exist.
7. **The spec is the current state and the plan; the log is why** (ADR-0001, ADR-0044). Why a thing is so, who decided
   it and what was rejected is a record of `adr/`; the spec refers to it by number.
8. **A change rewrites the text.** No patches ("since X, step 5 below is replaced by this"), no retelling of how it was
   before: the text says what is true now, and the earlier text is in git.
9. **A pointer to a list does not count it.** "Its steps and their state (`tasks.md`)", not "its steps 1 to 7": the
   number of the items is a copy of the list (rule 1) and drifts when an item is added. A status names the items it
   is about ("steps 1 to 4 done"), since those do not change.
