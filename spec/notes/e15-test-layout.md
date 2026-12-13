### E.15 Test layout (decided 2026-11-16)

The unit tests of level 1 (9.1) had grown to 449 with four private copies of "a temporary system", three fake terminals and two fake runners, one of which did not behave like the real runner in a dry run. The rules below are what keeps the tests cheap to maintain, and `test_architecture.py` enforces the rules that can be checked.

**One place for each shared double** (reworded 2026-11-23: the first wording, "`tests/helpers.py` holds everything they share", mixed the point, no private copies, with one file for all, and made `helpers.py` grow by a model that only five files need). Every double or tool that two test files use is defined once in `tests/`, never copied:

- `tests/helpers.py`: the doubles of the boundaries below, which nearly every test uses, and the shared tools (`call`, `TestCase`, `World`, the readers of the spec, the builders of recorded data);
- a model of the system that one group of tests needs lives in a module of its own, named for what it models: `tests/fresh_system.py`, the freshly installed Bazzite and the backup disk of the tests of `restore system` and its phase modules (`Fresh`, `RestoreWorld`);
- a tool that several test files share and that is not a double lives in a module named for what it does: `tests/fuzz.py`, the fuzzer of the readers of outside data and the table of what it fuzzes (used by five test files and `tools/measure.py fuzz`);
- a double that one test file needs stays in that file; when a second file needs it, it moves to one of the places above.

**Where the expected value comes from.** A test never computes what it expects with the code it tests. The expected value comes from one of three places:

| Source | Used for | Where |
|---|---|---|
| This spec | the command line of section 8 (commands, arguments, options, exit codes), the text of every generated file (E.8), which module may import which and who builds which command (tables of E.10), the help text (section 8), the references between the two: every `module.function` the spec names is defined in that module, and every section a comment or string of the code names exists (2026-11-24; a reference that leads nowhere fails, a changed function body does not); and that the tests start from the spec: every step of the tables of section 7 is named by a unit test (a step marked Deferred excepted), every test of the table of section 9 is in a test file or has a result recorded in the plan or a note | `test_spec.py`, `test_architecture.py`; they read the spec itself (`helpers.spec_section`, `helpers.code_blocks`) |
| Recordings of the real system | everything a parser reads | `tests/fixtures/` (E.6) |
| Written out in the test | behaviour: what was run, what is on disk, the exit code, the state | the test of the module |

**One exception, on purpose:** a test of a module that writes a text another module renders compares with that rendering, for example `test_send` and `test_disk` with `target.readme_text`. The code under test is the writer, not the renderer, and the rendering itself is pinned to the spec by `test_spec` (E.22); writing the text out a second time in those tests would be a copy that drifts.

A test of the first kind that fails means the code and the spec disagree; one of the two is changed, on purpose. Section 8 and E.8 are therefore always current: an option added to the parser without the spec fails `test_spec` (the first run found `install --enable-timers --yes`, `disk enroll --name --passphrase-file` and the `preflight` import of `exclude` missing from the spec). The code blocks of E.8 are compared byte for byte, so they are edited only together with `render.py`.

**Test doubles replace boundaries, not parts of the program.** The program touches the outside world in four places, each already a parameter of `Context` or one function, and each has exactly one double:

| Boundary | In the program | In the tests |
|---|---|---|
| Processes | `Runner._spawn`, and `Runner._spawn_pipe` for a pipeline of two (E.4) | `helpers.FakeRunner` (a pipeline is answered by the rules as `first + ["|"] + second`) (answers from rules; `missing=` for a program that is not installed), `helpers.SubvolumeRunner` (a model of btrfs subvolumes on the test tree: ids, UUIDs, `subvolume show`, `mv -T` and `mv -T --exchange`; the restore tests build on it) `fresh_system.Fresh` (the fresh system of the base VM image on that model, with `RestoreWorld` for the tests of `restore system` and its phase modules), and, used by one file each, `ExcludeRunner` in `test_exclude.py` (runs `cp`, `mv`, `rm` for real), `AdoptRunner` in `test_disk.py` (the key slots of an adopted disk) and `Snapshotting` in `test_savepoint.py` (btrbk making the savepoint directories). All inherit `Runner` and replace `_spawn` only, so the argument check, dry-run and the error text are the real code. A double that a second test file needs moves to a shared place (above) |
| Files of the system | `Host(root)` | `helpers.World`: a temporary directory as the root; paths are given as the program knows them, and nothing can be written outside it |
| Clock | `Context.now` | `helpers.FIXED_NOW` |
| Terminal | `sys.stdin`, `print` | `helpers.FakeStdin`, `helpers.call` (runs a handler as `main` does and returns the exit code or the error, stdout and stderr) |

A new fake runner that does not inherit `Runner`, or overrides `run` with its own argument list, fails `test_architecture`. Inside the program `mock.patch` is used only where no boundary exists yet (a constant such as `LARGE_FILE_BYTES`, `statvfs` in `pool_usage`); when a second test needs the same patch, the thing becomes a parameter.

**Tests are silent.** `helpers.TestCase`, the base of every test class, fails a test that lets anything through to stdout or stderr. It also turns a `DeprecationWarning` or `PendingDeprecationWarning` that the program (`atom-restore.*`) runs into into an error (ADR-0092, E.5). What the code prints or logs is captured and checked (`helpers.call`, `assertLogs`). Introducing this found six tests in which a warning required by the spec (a damaged `state.json`, a notification that could not be delivered, a failed cleanup) was printed and never checked, and passed or not depending on the order of the tests.

**One test file per module.** The tests of `disk.py` are in `test_disk.py`. Every module except `errors`, `__init__` and `__main__` has its file (checked). `test_spec.py`, `test_architecture.py` and `test_disk_format.py` (the formats on the backup disk, E.2) belong to no module; a tool of `tools/` is tested in the file of its name (`test_vm.py`, `test_decisions.py`, `test_lint.py` for `lint.sh`, `test_measure.py`), and `tests/prop/` holds the property tests (below).

**What a test asserts, in this order of preference:** the commands that were asked for and their `mutating` flag; the files and their modes; the exit code or the class of the error; the recorded state. The wording of a message is asserted only when the wording is the instruction to the person (a `State:` line, a command to run, the phrase to type). A test reaches a module through its plan function and its `cmd_*` handler, not through its private helpers.

**Safety properties are written out literally and stay that way,** even where the same value could be read from the code, because a change of code and test together would remove the protection unnoticed: the passphrase never appears in a command line; `disk enroll` has no option that answers the confirmation; `etc.tar` excludes the keys; nothing is removed before the verification passed; a dry run asks for no mutating command.

**Levels.** Level 1 never needs root and starts no program that changes the system; real programs are run only on a temporary tree (`tar`, `cp`, `mv`, `rm`, the built zipapp). What needs root or btrfs is a script run by the user (`tools/loop-test.sh`) until the VM of M4 exists, and is listed in the section of its command as "not covered by unit tests".

**Measuring the tests** (M7, 2026-11-24). Coverage says which code the tests reach; mutation testing says whether they would notice that code being wrong. `tools/measure.py` does both, from the virtual environment of the static checks (with `coverage`, `mutmut` and `pytest`, which runs the `unittest` tests unchanged; the unit tests themselves stay standard library only, 4.3). It reports and never fails anything. Settings are in `pyproject.toml`: the modules that are mutated are those that data safety depends on (2.1): every owner of a delete (the destructive commands of E.10 and the deletes of `spec/data/policies.json`) and those named there in `mutated_besides`, each with why; `test_architecture` is left out of the mutation run, because it reads the source that mutmut rewrites. A survivor that only changes what a message says (inside a `raise`, a `print`, a prompt or a logger call) is counted apart: the rule above asserts wording only where it is the instruction to the person. Every other survivor gets a test or a reason why it cannot matter, written here.

- Branch coverage, 2026-11-24: 96 % of `src/smartsnap` (4584 statements, 1510 branches); the lowest is `runner.py` (75 %), whose `_spawn` is the boundary that the doubles replace.
- Mutation testing, first run 2026-11-24, the eight modules: 6411 mutants; 5127 killed, 615 survivors only in a message, 669 survivors in the logic (90 % killed or message only; `target` 91 %, `send` 95 %, `restore_system` 85 %).
- **What the survivors found, and is fixed:** the flags of `cryptsetup open --test-passphrase` in `key_opens` (any could be wrong); a release command that cannot start at all; the checks of B1, B2 and the copy of B7, which no test ever made fail (the model now has faults: a receive without a received UUID, a read-only snapshot, a copy one file short); the command the person types again after a reboot. Before the run, the check of 9.2 had found A4 without any test.
- **Classes of survivors that are not bugs** (each found many times; a test would assert nothing the person depends on): `mutating=` inside the apply of a restore step, which runs only outside a dry run (the destructive ones are checked by `test_architecture` instead, E.10); `check=False`, `None` or `True` where the caller catches the error or reads the return code; the default of `.get` for a key that the parsed output always has (`Flags`, `Received UUID`); `encoding="utf-8"` and its spellings; the owners and labels that the test model does not change (`chown`, `chcon`), which T-ids and the SELinux checks cover in the VM; a branch that only the VM reaches (`--device` in the command to type again, checked by `vmtests/test_continue.py`).
- **Not done:** the other survivors are not looked at one by one. When a module of the list is changed, its mutants are run (`tools/measure.py mutants "atom-restore.<module>*"`) and its new survivors are looked at with the change.
- **Fuzzing of the readers of outside data** (M7, 2026-11-24). `tests/fuzz.py` starts from recorded output (and a configuration and a marker as atom-restore writes them) and breaks it the ways another version of a tool, a damaged file or a partial read would: a line dropped, doubled, cut or reordered, a character of meaning inserted (`:`, a tab, a quote, a bracket, NUL, other scripts), a number made huge, negative or a word, in JSON a key dropped or a value of another type. The contract is that of E.10: a result, or an error that `main` turns into a message (`ParseError` for `parsers`, any `ProgramError` for the others), never another exception. Its table had 17 readers, chosen by hand ("the readers with recorded output"), which missed the readers of the backup disk; since M10 (ADR-0011) `test_architecture` finds the readers (E.10) and fails on one that is neither a row nor an exemption with its reason (`fuzz.EXEMPT`, 13). The rows (30) are the readers of `parsers`, `config.load_config`, `config_edit.parse_toml` and `plan_missing_keys`, `target.parse_marker`, `restore_after.parse_flatpak_list`, `snapshots.parse_date` and `read_labels`, and the readers of the disk and the pool: `bundle.open_bundle`, `restore_etc.read_tar` and `_ini`, `state.load_state`, `progress.Progress.load`, seeded from the golden files of E.2. The test file of each module runs its rows (`fuzz.ModuleRows`), 300 cases each, on every run, together with the inputs that once crashed them (`tests/fixtures/fuzz-cases/<reader>/`, ADR-0020), and `tools/measure.py fuzz [CASES [SEED]]` runs many more with a new seed (standard library only). Its edits are those of real output, which a generator of arbitrary values does not know; structured and stateful inputs are the property tests (ADR-0014), feedback from coverage is deferred (ADR-0028). The earlier sentence here, that Hypothesis would be a dependency of the tests, was a choice of the assistant (ADR-0013).
- Fuzzing, first runs 2026-11-24: 3000 cases per reader found five that crashed. `rpm-ostree status`, `findmnt` and `lsblk` trusted the shape of their JSON (a deployment that is a string, a list where an object belongs: `AttributeError`, `TypeError`); `passwd` and `group` called `int()` on the id field (`ValueError` on an empty or a word id). The JSON readers now check the shape they use and name the place (`parsers._object`, `_objects`, `_text`, `_texts`), the account readers say which line has no number. Since then 5000 cases with three seeds and 20000 with a fourth (340000 inputs) found nothing. **M10, 2026-11-26:** the new rows found two more: `restore_etc.read_tar` let `tarfile.ReadError` through on a damaged archive (now a `Failure` naming it), and phase A read `rpm-ostree status` with its own `json.loads` and trusted its shape (a deployment that is a string: `AttributeError`); it now reads it through `parsers.parse_rpm_ostree_deployments`, which checks the fields phase A uses. Their inputs are kept as cases.

**The hook** `tools/hooks/pre-commit` (set up with `git config core.hooksPath tools/hooks`) runs the unit tests, then the property tests and `tools/lint.sh` when their tools are installed, before every commit, about 24 seconds; it tests the working tree, not only what is staged. All run without the network (below). `tools/hooks/commit-msg` warns when a change of a decision of the spec has no `Decision:` trailer (ADR-0001).

**No network in a run** (M8, decided 2026-11-25, user: no needless writes to the SSD and no time spent on downloads). A test run, of either level, and the lint reach nothing beyond the machine; what a run needs from outside is brought in once, by a step of its own, and the run takes it from the disk. The rule is enforced, not only kept, so that a download that creeps in fails instead of costing time unnoticed (a Flatpak install had been updating the runtimes of the VM from Flathub, about 1 GB per run, E.20):

- level 1 and the lint: the hook runs them in a network namespace of their own as the same user (`unshare --map-current-user --net`; with `-r` the uid would be 0 and a check of root would take the other branch); where the kernel allows no user namespace the hook says so and runs them as they are;
- level 2: the guest's network reaches the host's forwarded ssh port and nothing else (QEMU `restrict=on`, E.19); the data set takes busybox from the VM directory and builds its Flatpak in the VM (E.20);
- the steps that do use the network are the setup by hand, each run once and on purpose: `vm.py build` (dnf in the QEMU image), the ISO of the base image, the tools of the virtual environment, and `vm.py fetch` (E.19), which brings in what the tests take from outside, pinned by digest. A run that misses a fetched file stops with `run python3 tools/vm.py fetch`; it never downloads it itself.

Not done on purpose (the scope of M8 is the minimum): no list of assets with their hashes beside `fetch`, no hash of the assets in the cache key beyond the busybox archive, no opt-in test against the real Flathub. Each is added when a problem it solves is seen.

**Static checks** belong to development (4.3): the best tool for the task, in a virtual environment in the home directory (`~/.venvs/smartsnap-dev`), and nothing installed on the host outside it. `tools/lint.sh` runs them (`ruff`, `pylint`, `radon`, `shellcheck-py` and `vermin`; its header says how to make the environment): `ruff check` with the rules for mistakes only (pyflakes, pycodestyle, bugbear; `pyproject.toml`), `pylint`'s duplicated-code check at 5 lines over `src`, `tests`, `tools` and `vmtests`, `vermin` against the minimum Python of `spec/data/languages.json` (E.5) and `shellcheck` over `tools/*.sh` must pass; a report of module size, functions of complexity grade C or worse and the maintainability index follows, and for `tools`, `vmtests` and `tests` the functions of grade D or worse and the index below A. Measurements (2026-11-16): 2375 source lines in 24 modules, the largest `exclude.py` with 347 (473 before the split of E.10); every module has maintainability grade A; no import cycles; the layers of E.10 hold (checked once with `import-linter`, which is not kept in the project because `test_architecture` enforces the table). Without the virtual environment, `python3 -X dev -W error::ResourceWarning -m unittest discover -s tests` is the strictest run available.

**Property tests** (M10, ADR-0014). `tests/prop/` holds the tests that Hypothesis drives, from the virtual
environment; without it they are skipped, so the unit tests still run on a bare Python. The hook runs them with the
profile `hook` (25 cases each, the same cases every time, so a commit is never refused by chance);
`HYPOTHESIS_PROFILE=thorough` draws 500 new ones. `test_restore_rerun`: `restore system` on the doubles, interrupted
at any change of the run, before or after the change is made, then run again, reaches the tree and the steps of an
uninterrupted run and removes nothing more (7.2, D7); a crash between two of Python's own writes is not modelled.
`test_formats`: round trips of the marker, the snapshot names, the savepoint labels and `config.json` written and read back,
and documents of the right shape with any values for `check` and `status` (state.json) and for `read_tar`. They found
at once that `check` and `status` trusted the shape of `state.json` (a list where a time belongs: `TypeError`); since
then `state.check_shape` checks the type of every key they read, and a file that fails it is set aside as a damaged
one is (E.12).

**Test files by zone** (M10, ADR-0032, ADR-0033; the zones of 4.3). Each test file belongs to one zone, and the
reports give the number of tests per zone and level, not one number (`tools/zones.py`, which the hook prints). The
zone comes from a rule: `tests/test_<x>.py` and `tests/prop/test_<x>.py` belong to the program when `<x>` is a module
of `src/smartsnap`, to development when it is a tool of `tools/`; `vmtests/test_*.py` test the delivered program. The
files the rule cannot place, and only those (`test_zones` fails on a file in no zone, on a row the rule makes
needless, and on a row of a file that does not exist):

| File | Zone | Why |
|---|---|---|
| `tests/test_spec.py` | program | the contract between the spec and the program: command line, generated files, steps |
| `tests/test_architecture.py` | program | the structure of the program: modules, owners, readers, the word Bazzite |
| `tests/test_disk_format.py` | disk formats | the golden files of E.2 |
| `tests/prop/test_restore_rerun.py` | program | `restore system` interrupted and run again |
| `tests/prop/test_restore_answers.py` | program | `restore system` under wrong answers (ADR-0120) |
| `tests/prop/test_restore_failures.py` | program | `restore system` when a command fails (ADR-0120) |
| `tests/prop/test_formats.py` | disk formats | round trips of what is written to the disk, and documents of any values for its readers |
| `tests/test_observe.py` | development | the comparison of `vmtests/observe.py`, a measurement of installations (M13 step 2), not a test of the program |
| `tests/test_scenario.py` | development | the variants of the cached source of `vmtests/scenario.py` and what a scenario needs of it (ADR-0090), not a test of the program |
| `tests/test_tdiff.py` | development | the reading of manifests and the check of `vmtests/tdiff.py`, the oracle of T-diff (M13 step 5, ADR-0088), not a test of the program |

The rows of the fuzzer that read the disk (E.15 above) run inside the test files of their modules and count there.
The lists of exceptions of the tests stay next to their rule, each entry with its reason (ADR-0033):
`fuzz.EXEMPT`, the exceptions of `spec/data/policies.json`, `test_spec.HIDDEN_COMMANDS`, `test_spec.GLOBAL_OPTIONS`,
`test_spec.NOT_CODE`.

**What keeps the lists of the layers complete** (M10): `test_lint` fails on a `*.py` or shell script outside the
patterns of ruff or shellcheck (ADR-0021), `test_measure` on modules of `[tool.mutmut]` other than those named above
(ADR-0022), `test_architecture` on a reader of outside data without a row of the fuzzer (E.10, ADR-0011). The tools of
the environment are declared in `pyproject.toml` (`[dependency-groups]`, PEP 735; ADR-0024).

**Before a milestone is closed** (M10, ADR-0017): `tools/measure.py mutants` over the modules it changed, and
`tools/measure.py fuzz` with a new seed; what they find is written here.

- **M10, 2026-11-26.** Fuzzing: 3000 cases for each of the 30 readers, seeds 864457931 and 443675791: nothing.
  Mutation of the functions M10 changed (817 mutants in 11 modules, 95 % killed or message only). They found that
  no unit test reached the apply of C1: the double's `restorecon -n` was always clean, so the step was found done
  and `restorecon -R` never ran, and even `Step("C1", plan, None, verify)` survived. The double now has labels that a
  `restorecon -R` fixes (`fresh_system.Fresh.relabel_fixes`), C1 has tests that apply it and that fail it, and its
  branch for a system without SELinux, which verify made unreachable, is gone. The other survivors are of the known
  classes: the lines of the plan of `disk enroll` shown before the confirmation (their text), `check=` where the
  caller reads the return code, the `encoding` spelling and a mode equal to the default under the test's umask
  (`state.update_state`), `--` before an absolute path (`restore path`).
- **Found by that run, not fixed:** `tools/measure.py mutants` mutates only the modules of `[tool.mutmut]`, so the
  functions of other modules (here `state`, `parsers`, `restore_etc`, `restore_after`, `context`, `snapshots`) were
  mutated in a copy of the project with a wider list; and mutmut copies only `also_copy`, which lacked `CLAUDE.md`
  that `test_decisions` reads (added). A way for `mutants` to take other modules is left for when it is next needed.

**The layers of checking** (M10, ADR-0023). Each layer catches a class of defects and has holes of its own; a defect
that passes all of them passes through the holes that line up, so a hole is written here when it is found, and a list
that a layer depends on is checked by a test where one can be.

| Layer | Catches | Known holes |
|---|---|---|
| Unit tests (level 1, 9.1) | the behaviour of each module against the doubles of its boundaries | what the real commands do beyond the doubles; what needs root or btrfs |
| `test_spec` | drift between the spec and the code: the command line, the generated files, the README of the disk, the references both ways, steps and named tests without a test | the meaning of prose; a rule that the code keeps but the spec states wrongly in words |
| `test_architecture` | imports against the module table, the portable part on Python 3.9, the owners of external commands, `mutating=` on every destructive call, doubles that inherit `Runner` | commands passed as shell strings (the VM harness); the same constant written in two modules (ADR-0003 was found by grep) |
| `test_decisions` (ADR-0001) | a decision log out of step with its index, its links, its tests and the history | whether a change should have had a record (the `commit-msg` hook only warns) |
| `test_gaps` (ADR-0125) | the table of E.20 of what the doubles cannot show names a VM test that is not there | whether a gap is covered, or a row is missing |
| Lint (`tools/lint.sh`) | mistakes (ruff), duplicated code, the minimum Python (vermin), shell scripts (shellcheck) | style is not checked on purpose; the patterns are checked by `test_lint` (ADR-0021) |
| Coverage | code no test reaches | code reached and not checked |
| Mutation (`tools/measure.py mutants`) | code whose change no test would notice | only the modules of data safety (ADR-0022); survivors in messages counted apart; the survivors are not looked at one by one (above) |
| Fuzzing (`tests/fuzz.py`) | readers of outside data that crash on broken input | only the readers in its table (ADR-0011); no feedback from coverage (ADR-0028) |
| Property tests (`tests/prop/`, ADR-0014) | invariants over generated inputs and sequences: a rerun after an interruption, round trips, documents of any values | only with the virtual environment; crashes between Python's own writes; the doubles, not the real commands |
| Golden files of the disk formats (4.3) | a writer or reader that changes the format unnoticed | a format that is not in them |
| VM tests (level 2, E.20) | the real btrfs, LUKS, rpm-ostree, systemd and reboots, end to end | the graphical login and the file manager's mount (E.20); A4; one base image (Kinoite only on request, E.20) |
| Host tests and the drill (level 3) | what only the real machine has: its disk, its udev, its desktop | the real `restore system` is never run on the working machine (9.1) |

