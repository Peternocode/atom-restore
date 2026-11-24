### E.15 Test layout (decided 2026-11-16)

The unit tests of level 1 (9.1) had grown to 449 with four private copies of "a temporary system", three fake terminals and two fake runners, one of which did not behave like the real runner in a dry run. The rules below are what keeps the tests cheap to maintain, and `test_architecture.py` enforces the rules that can be checked.

**One place for each shared double** (reworded 2026-11-23: the first wording, "`tests/helpers.py` holds everything they share", mixed the point, no private copies, with one file for all, and made `helpers.py` grow by a model that only five files need). Every double or tool that two test files use is defined once in `tests/`, never copied:

- `tests/helpers.py`: the doubles of the boundaries below, which nearly every test uses, and the shared tools (`call`, `TestCase`, `World`, the readers of the spec, the builders of recorded data);
- a model of the system that one group of tests needs lives in a module of its own, named for what it models: `tests/fresh_system.py`, the freshly installed Bazzite and the backup disk of the tests of `restore system` and its phase modules (`Fresh`, `RestoreWorld`);
- a double that one test file needs stays in that file; when a second file needs it, it moves to one of the places above.

**Where the expected value comes from.** A test never computes what it expects with the code it tests. The expected value comes from one of three places:

| Source | Used for | Where |
|---|---|---|
| This spec | the command line of section 8 (commands, arguments, options, exit codes), the text of every generated file (E.8), which module may import which and who builds which command (tables of E.10), the help text (section 8), the references between the two: every `module.function` the spec names is defined in that module, and every section a comment or string of the code names exists (2026-11-24; a reference that leads nowhere fails, a changed function body does not) | `test_spec.py`, `test_architecture.py`; they read the spec itself (`helpers.spec_section`, `helpers.code_blocks`) |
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

**Tests are silent.** `helpers.TestCase`, the base of every test class, fails a test that lets anything through to stdout or stderr. What the code prints or logs is captured and checked (`helpers.call`, `assertLogs`). Introducing this found six tests in which a warning required by the spec (a damaged `state.json`, a notification that could not be delivered, a failed cleanup) was printed and never checked, and passed or not depending on the order of the tests.

**One test file per module.** The tests of `disk.py` are in `test_disk.py`. Every module except `errors`, `__init__` and `__main__` has its file (checked). `test_spec.py` and `test_architecture.py` are the two files that belong to no module.

**What a test asserts, in this order of preference:** the commands that were asked for and their `mutating` flag; the files and their modes; the exit code or the class of the error; the recorded state. The wording of a message is asserted only when the wording is the instruction to the person (a `State:` line, a command to run, the phrase to type). A test reaches a module through its plan function and its `cmd_*` handler, not through its private helpers.

**Safety properties are written out literally and stay that way,** even where the same value could be read from the code, because a change of code and test together would remove the protection unnoticed: the passphrase never appears in a command line; `disk enroll` has no option that answers the confirmation; `etc.tar` excludes the keys; nothing is removed before the verification passed; a dry run asks for no mutating command.

**Levels.** Level 1 never needs root and starts no program that changes the system; real programs are run only on a temporary tree (`tar`, `cp`, `mv`, `rm`, the built zipapp). What needs root or btrfs is a script run by the user (`tools/loop-test.sh`) until the VM of M4 exists, and is listed in the section of its command as "not covered by unit tests".

**Static checks** are development tools, not dependencies: the delivered file stays standard library only, and nothing is installed on the host outside a virtual environment in the home directory (`~/.venvs/smartsnap-dev`, with `ruff` and `mypy`). `tools/lint.sh` runs them (the environment is `~/.venvs/smartsnap-dev`, with `ruff`, `pylint`, `radon`, `mypy` and `shellcheck-py`; its header says how to make it): `ruff check` with the rules for mistakes only (pyflakes, pycodestyle, bugbear; `pyproject.toml`), `pylint`'s duplicated-code check at 5 lines over `src` and `tests`, and `shellcheck` over `tools/*.sh` must pass; a report of module size, functions of complexity grade C or worse and the maintainability index follows. Measurements (2026-11-16): 2375 source lines in 24 modules, the largest `exclude.py` with 347 (473 before the split of E.10); every module has maintainability grade A; no import cycles; the layers of E.10 hold (checked once with `import-linter`, which is not kept in the project because `test_architecture` enforces the table). `mypy` is not configured yet: its first run (2026-11-16, `--python-version 3.10 --check-untyped-defs src/smartsnap`) reported 51 findings, nearly all of one cause, `Context.cfg` being `Optional` for the portable commands while every other command uses it without a check; that is decided together with the first portable command in M3. Without the virtual environment, `python3 -X dev -W error::ResourceWarning -m unittest discover -s tests` is the strictest run available.
