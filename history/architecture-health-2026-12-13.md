# Architecture health of the whole project (the pass of 2026-12-13)

The report of one read-only pass of the skill `architecture-health`. It was given in the chat first, in Russian, and is
written here on the word of the user ("write all this to a file"): the same report in English, the language of the files
of the project. The pass changed nothing in the project and wrote no decision record. The findings are proposals of the
assistant, not decisions: which of them to take, and in what order, is for the user to say, one finding at a time. If a
line below disagrees with the spec, the spec is right. The tree was the commit `4aca555`, clean.

Scope: the program `src/smartsnap` (50 modules, about 10 250 lines); the development zone `tests/`, `vmtests/`, `tools/`
with the hooks (100 modules, about 20 400 lines); the formats on the backup disk, looked at only through E.2, E.22 and
the tests (no file on a disk was read). The deepest slice, asked for by the user: the policy of free space before and
during the writes of data (section 4).

## 1. Goal and quality attributes (as confirmed in step 0)

Goal: from one backup disk, restore the working state of Bazzite without losing data, and check this cheaply and
honestly.

Three zones, each judged by its own row of spec 4.3 (the user widened the scope from "one Python file" to the whole
project, and confirmed it):

- The program: `src/smartsnap`, delivered as the zipapp `build/atom-restore`; stdlib only, Python 3.9, no network,
  nothing layered.
- Development: `tests/`, `vmtests/`, `tools/` and the venv `~/.venvs/smartsnap-dev`; the best tool is allowed, the cost
  in time and in SSD writes is low.
- The formats on the backup disk: format numbers; readable by later versions and by a person without the tool.

Attributes in order of priority:

1. Data safety and a working system after the restore (spec 2.1, D6/D7, ADR-0066, ADR-0106).
2. The result is checked by fact, not by a double or a setting (2.1, ADR-0105, ADR-0109; E.20 "what the doubles cannot
   show").
3. Cheap, repeatable checks (4.3, E.15, E.20; the VM tests take 10 to 40 minutes and write about 49 GB per full run,
   `tools/vm.py writes`).
4. One decision, one place (`CLAUDE.md`, `spec/README.md`).
5. The program runs on a bare Atomic system (4.3, ADR-0015, D8).

Hard constraints: the formats stay readable (a format number; a change only adds fields or takes a new number; 4.3, E.2,
E.22); no network in a run; no root on the host.

Systems: Bazzite 44 (the VM `base`, record `tests/fixtures/environment-base.json`) and Bazzite 45 (`base3`) are
supported and tested (2.3). The VM `kinoite` (Fedora 44, ostree 44.1.7) has a record, but Kinoite is not supported yet
(2.1, ADR-0037). Silverblue is promised and has no record. `base2` is a second install of the same ISO, used by
`vmtests/observe.py`, no record. The development host: appendix A.

Where the architecture is recorded: for the program, E.10 (`spec/notes/e10-code-layout.md`: the module table with
"Uses", the owners of commands, the owners of policies, the portable part D8, the readers that are fuzzed),
`spec/data/sources.json`, `spec/data/policies.json` and `tests/test_architecture.py`. For development, E.15 "The layers
of checking" (ADR-0023) with "What keeps the lists of the layers complete" (`test_lint`, `test_measure`,
`FuzzedReaders`), E.19, E.20, `tools/lint.sh`, `tools/measure.py` and the hook `tools/hooks/pre-commit`. For the formats,
E.2 and E.22, the golden files and the fuzz.

## 2. Summary

- The layers are in order. The program has 326 internal edges, none outside the table of E.10, no cycles, no
  third-party packages; `test_architecture` passes (25 tests). The development zone has 148 edges and no cycles.
- The weak places are not in the layers. The heaviest: the way back (attribute 2) is checked neither on a VM nor by
  mutations. The policy of space of ADR-0129 exists and works for the three biggest writes of the restore, but the
  recognition of "the disk is full" lives in one place, and the biggest writers bypass it.
- `restore_system`, `progress` and `install` hold several jobs each. The development zone is measured worse than the
  program.

## 3. What the scripts showed

- **The model.** For the program it is the table of E.10, which `test_architecture` already checks, so no separate model
  file is needed. For the development zone it is my reading of 4.3 and of E.15 "The layers of checking": the tests
  depend on `helpers`, `fresh_system`, `fuzz`; `vmtests` on `scenario`, and that on `vm`, `tdiff`, `build`.
- **The comparison.** 326 edges agree, 14 rows of the owners of commands, 5 policies (8 modules that delete are
  declared) and the readers of outside data under the fuzzer. No divergence in imports.
- **Policies (`policies.py`, 19 kinds of calls).** An owner exists and is checked for time (`text`), processes
  (`runner`), deletes and serialization (`store`). Three `--json` outputs print by themselves, and this is written in
  `store.py`. Without an owner: file modes and the owner of files (5 modules), and the write of a whole file outside
  `files` (finding 8).
- **Boundaries (`boundaries.py`).** 41 commands and 100 paths. The most modules: `btrfs` (9), `findmnt` (7),
  `systemctl` (7), `du` (5). One question asked in several places: `du` (finding 4), and small ones `systemctl` and
  `findmnt` (finding 8).
- **Systems.** The records `tests/fixtures/environment-*.json` hold 91 needs per system. On Bazzite 44 and 45 only two
  Perl modules are missing (see section 7). Kinoite has no Perl; the reason is written in `spec/data/environment.json`
  (Q33).

## 4. Free space (the focus of the user)

The policy is already decided: ADR-0129, accepted by the user on 2026-12-12, with an audit made by the same method. I
checked its table against the code of today. The policy has three parts, each with an owner by role:

- decide: `context.shortage` and `RESERVE` (`context.py:152-169`);
- recognise "the disk is full": `runner._failed` (`runner.py:159-164`);
- undo what a failed write left: `progress.clear_unfinished` (`progress.py:309-326`).

By size of the operation, from the biggest to the smallest:

| Operation | Size | Checked before the write | On a lack of space |
|---|---|---|---|
| The backup: btrbk (`snapshot.py:42`), the first time the whole `home` | the biggest in total | no, btrbk counts by itself. After the send `send.py:233` writes the usage; `check.py:52,67` warns below 30 GiB | `check=False`, its own text from the last 8 lines, no hint |
| B1 `btrfs send` into `btrfs receive` of `home` (`restore_system.py:184`) | hundreds of GB | yes, twice: the sum at the gate (`:336-358`) and the plan of the step (`:163-177`), reserve 1 GiB, credit for its own unfinished receive | said. The real text of `btrfs receive` was confirmed on 2026-12-13 (E.20, `test_no_space`). The unfinished receive is deleted at the next run |
| B7 the receive of `var` (`restore_var.py:243-251`) | tens of GB | yes, in the sum and in the plan | as B1 |
| C2 `flatpak install` (`restore_after.py:127`) | tens of GB | no, so decided by ADR-0129 | `check=False`: stderr is not read, the person is told "it needs the network" |
| A3 `rpm-ostree` (`restore_os.py`) | GB in the ostree repository | no, so decided | said, through `_failed` |
| `restore path` (`cp -a`), the copy of `--nocow` | any | yes (`restore_path.py:86`, `exclude.py:219-224`) | said, where the previous version is, or the copy is not started |
| A0/A5 `ostree admin deploy` into `/boot`, a separate 2 GiB (`wayback.py`) | hundreds of MB | no, `/boot` is measured nowhere | said, if the command goes through Runner |
| B6 `/etc` (`cp`, `tar`, `atomic_write`) | MB | no, held by the reserve that the sum leaves | an `OSError` in one line |
| The manifest of `home` (`home_manifest.py:56-67`) | MB, grows with the number of files | no | `set -eu` and the return code; the `.part` file is deleted |
| `state.json`, `run.log`, `outcome.json`, the bundle, the config (31 calls of `atomic_write`) | KB | no, held by the reserve | the temp file is deleted, the old file stays (`files.py:61-66`) |

The gaps against the policy are in findings 2, 3 and 4. A list of "what writes much" exists nowhere except in the prose of
ADR-0129. If a new big write appears without a check, no test fails (rule 2 in section 9).

## 5. Findings

| # | Title | Severity | Attribute hurt |
|---|---|---|---|
| 1 | The way back is checked the weakest | High | 2 |
| 2 | The recognition of "the disk is full" lives in one place and the biggest writers bypass it | Medium | 2, 4 |
| 3 | The sum at the gate does not cover what the restore adds by itself | Medium | 2 |
| 4 | The size of a tree is measured six times in five modules, an unchangeable snapshot again | Medium | 4, 3 |
| 5 | The restore engine is concentrated in two modules with several jobs | Medium | 1, 2 (indirectly) |
| 6 | `install.py`: a function of class E, third place by edits | Low to medium | |
| 7 | The development zone is measured worse than the program | Low | 3, 4 |
| 8 | Small copies of questions that have an owner | Low | 4 |

### 1. The way back is checked the weakest. High.

- *Hurts attribute 2.*
- *Evidence:*
  - In E.20 the row "failing boot" says `none yet` (`e20-vm-scenarios.md:210`), and Q41 has already happened on a real
    machine.
  - `wayback` (209 sloc) and `restore_os` are not in `[tool.mutmut]` (`pyproject.toml:43-57`).
  - `test_measure.py` derives the list of mutants from the owners of the five "destructive" rows (`destructive_commands`),
    and `ostree admin deploy` and `rpm-ostree rebase` are not in this class.
  - Of the 7 rows of E.20 without a VM test, four touch attributes 1 and 2 (by my assignment): failing boot, a closed
    terminal (the disk stays open), a power cut between the writes of Python, and a terminal at the login (Q43).
- *Why it matters:* M12 is ready to run, and its only safety net is this path. The doubles cannot show it (ADR-0125).
- *Proposal:*
  - Order the rows of E.20 by the attribute they touch and write the VM test "failing boot" first.
  - Add `wayback` and `restore_os` to `mutated_besides` with a reason. Or introduce a class "changes what the system
    boots from" in `destructive_commands`, and `test_measure` will pick them up by itself.

### 2. The recognition of "the disk is full" lives in one place, and the biggest writers bypass it. Medium.

- *Hurts attributes 2 and 4.*
- *Evidence:*
  - The hint is added only on the default path (`runner.py:159-164`); `NO_SPACE` is used nowhere else.
  - It is bypassed by `restore_after.py:127-134` (C2), `snapshot.py:42-47` (every backup) and `home_manifest.py:60-65`.
  - The package has no `errno` and no `ENOSPC`, so an `OSError` from a write of Python itself is not recognised,
    though ADR-0129 item 4 promises both cases.
  - The ADR promises the text `ran out of space on <path>` with the remainder, and the code gives a fixed phrase with
    no path and no numbers (`runner.py:20-21`). The spec has no such message.
- *Why it matters:* after several hours of a restore on a full pool the person will be told about the network. A backup
  on a full disk will show the tail of btrbk without "free some space".
- *Proposal:* move the recognition into a function over `CommandResult` that the calls with `check=False` call too.
  Write the text of the message into the spec.

### 3. The sum at the gate does not cover what the restore adds by itself. Medium.

- *Hurts attribute 2 and the goal of the restore.*
- *Evidence:*
  - `check_space` adds only `home` and `var` (`restore_system.py:343-351`).
  - The image (A3), Flatpak (C2) and `/boot` (A0/A5) are marked "Checked before: no" in ADR-0129 (items 2 and 6). This
    is a conscious decision, but the gate does not show it.
  - C2 runs after B7 on the same pool.
- *Why it matters:* the gate lets it pass and says "nothing is changed", and C2 stops hours later. The data are whole and
  the system boots, but the restore does not reach the end.
- *Proposal:* print on the gate a line "not counted: image, Flatpak, /boot". Count Flatpak by the sizes from the package,
  if they are there. The decision is the user's: ADR-0129 chose not to estimate.

### 4. The size of a tree is measured six times in five modules, and the size of an unchangeable snapshot again. Medium.

- *Hurts attributes 4 and 3.*
- *Evidence:*
  - `du -sb` is in `restore_system.py:167` and `:344`, `restore_var.py:243`, `progress.py:305`, `restore_path.py:86`,
    `exclude.py:219`.
  - The guard against an empty output is everywhere except `restore_var.py:243` (`split()[0]`).
  - `check_space` writes the sizes into `state["space"]` (`:357`), but the plans of B1 and B7 measure again. The backup
    snapshot is read-only, its size does not change.
  - ADR-0129 itself calls this work minutes on a big `home`.
- *Proposal:* one function `tree_bytes(ctx, path, what)` in `context` next to `shortage`, and the reading of
  `state["space"]` in the plans of the steps.

### 5. The restore engine is concentrated in two modules with several jobs. Medium.

- *Hurts attributes 1 and 2 indirectly: every change of the restore lands here.*
- *Evidence, `restore_system.py`:*
  - 544 sloc, 44 edits and 1601 changed lines in 29 days (first place), MI 12.67 (B; only `compare` is worse), 24
    internal imports, four functions of class C.
  - The jobs: the pool (`plan_pool` :51), the steps of `home` B1/B2/B4/B5 (`PhaseB` :126-248), the gate (`Asker` :598,
    `hold_terminal` :577), the sum of space (`check_space` :336), the runners of the phases (:361-533), the command
    (:631).
  - The neighbouring phases are already in their own modules (`restore_os`, `restore_etc`, `restore_var`,
    `restore_after`); the steps of `home` have none. No split is in the plan (`10-plan.md`, `history/plan.md`).
- *Evidence, `progress.py`:*
  - Six jobs: the state and the black box (:35-118), the log and the tee (:120-195), the frame of the steps (:210-282),
    the unfinished receive and its space (:283-327), the exchange of the subvolume (:329-383), the reboots and the
    autostart (:385-470).
  - The pair `progress` and `restore_system` changes together in 75 % of the cases (15 commits). The history is short,
    so this is weak evidence; an import between them exists.
- *Proposal:* after the example of `restore_var`, move the steps of `home` into a `restore_home` and the gate into a
  module of its own. Out of `progress` move the receive (`begin_receive` ... `clear_unfinished`) and the continuation
  (`want_reboot` ... `waiting_for_reboot`).

### 6. `install.py`: a function of class E and the third place by edits. Low to medium.

- *Evidence:*
  - `apply_install` E (35) at `install.py:364`, `format_plan` D (26) at `:291`, `plan_install` C (19) at `:220`.
  - The limit of the project, "the limit to watch is D", is exceeded, and `lint.sh` passes: the report is not a gate.
  - 27 edits, 16 internal imports.
- *Proposal:* split the plan, the text of the plan and the apply.
- `exclude.py` with three functions of D is not included here: Q39 already asks for a review of the mechanism.

### 7. The development zone is measured worse than the program. Low.

- *Hurts attributes 3 and 4.*
- *Evidence:*
  - `lint.sh:43-54` runs radon (size, complexity, MI) only over `src/smartsnap`.
  - The duplicate check of pylint covers `src/smartsnap tests` (`:32`), without `tools` and `vmtests`.
  - Coverage is counted only over `src/smartsnap` (`pyproject.toml:33`).
  - `tools/environment.py` (631 sloc) and `tools/vm.py` (623 sloc, 18 dependants, 14 edits) are bigger than any module
    of the program.
  - Ruff and shellcheck cover everything, and `test_lint` keeps their list complete.
- *Proposal:* a radon report over `tools`, `vmtests` and `tests` in the report-only form, and `tools vmtests` into the
  duplicate check.

### 8. Small copies of questions that have an owner. Low.

- *Hurts attribute 4.*
- *Evidence:*
  - `systemctl is-active`: `context.py:137` (returns a bool), `install.py:93` and `wayback.py:209` (the state word).
  - `findmnt -n -o UUID -M`: `disk.py:138` and `:244` lowercase the answer, `send.py:211` does not.
  - The constant `'differences.json'` is defined in `bundle.py:28` and written out in `target.py:116`. The constant
    `'/proc'` is defined in `transfer.py:19` and written out in `exclude.py:102,158,247`.
  - `home_manifest.py:67` replaces the file through `.part` and `os.replace` without fsync, while `files.atomic_write`
    syncs the file and the directory. `restore_system.py:240` writes the note with a plain `open(..., "w")`.
  - `restore_system.py:238` puts a hand check of `dry_run` where the step is not executed in a dry run anyway
    (`test_architecture.py:160-162`).
- *Proposal:* `context.unit_state`, `target.mounted_uuid`, and an import of the constants.

## 6. Change scenarios

1. **Kinoite and Silverblue as flagships (M11, Q33: btrbk without Perl).**
   - The call of btrbk is one: `snapshot.btrbk` (`snapshot.py:38-48`). The knowledge of btrbk is spread over five
     modules: `install` (20 mentions), `send` (16), `render` (13), `preflight` (11), `snapshot` (11).
   - The boundary is one, but there is no "btrbk adapter". The plan waits for Fedora (`limited M11`).
   - The VM tests run only on `base` (E.20:124).
2. **The real restore and Q41/Q43 (M12).**
   - What changes: `wayback`, `progress`, `restore_after`, `restore_system`, `restore_os`, `restore_abandon`,
     `blackbox`: one boundary.
   - There is nothing to check the changes with (finding 1).
3. **Another OS backend (Q25, bootc composefs).**
   - `rpm-ostree` and `ostree` stand only in `capture`, `preflight`, `restore_os`, `restore_etc`, `wayback`, as in the
     table. The ostree paths are also in `context.py:92`, `preflight.py:26`, `wayback.py:91`, `restore_os.py:22`.
   - The change stays inside one boundary, and the plan is sound.
4. **Extending the policy of space (a new big write, an estimate of the image or of Flatpak).**
   - It touches `context`, `runner`, `restore_system`, `restore_os`, `restore_after`, `progress`, `restore_var`,
     `restore_path`, `exclude`: nine modules for one decision. Hence findings 2 to 4.

## 7. Questions (no evidence)

- `findmnt -J -M <pool>` is the same call in `preflight.py:112` and `install.py:117`: whether it is the same question,
  I did not read.
- The reads of `btrfs subvolume` in `capture.py:101`, `exclude.py:191,426` and `preflight.py:86`, beside
  `context.is_subvolume` and `subvolume_info`: not read.
- `du -sb` counts apparent bytes, while btrfs occupies allocated ones (compression, reflink). This concerns both the need
  and the credit for an unfinished receive (`progress.py:305`). ADR-0129 writes that this was not checked on a recorded
  system.
- `/boot` as a separate partition of 2 GiB on Bazzite: ADR-0129 did not check it again. What `ostree` itself does on a
  full `/boot` I did not find.
- On both Bazzite records `perl(IO::AIO)` and `perl(Text::CharWidth)` are missing. `environment.py:508-528` treats as
  optional only a `require` under `eval`; for these two I did not read.
- `compare.py` (MI 10.92, the functions `fold` and `var_lines` of class D): it is not among the 15 most often changed
  files; no evidence of harm.

## 8. Keep

1. The executable architecture: the table of E.10 with `test_architecture`, `policies.json` and `sources.json`. The
   lists are kept complete by `test_lint`, `test_measure` and `test_gaps`. This needs no replacement by a hand-written
   model.
2. The check of needs against systems: `tools/environment.py` takes the needs from the code, the records are taken for
   three systems, the known lacks are written with a reason.
3. The method of ADR-0129: an audit by search, a table, prior art, "What it assumes", then a real kernel
   (`test_no_space.py`) closed two assumptions. The policy came out without a new module.
4. The zones of 4.3 and the list "what the doubles cannot show" with `test_gaps` and the count in the hook (7 of 10): the
   debt is visible and counted.
5. `files.atomic_write`, `store.dumps` and `Runner` with one `_spawn`: the doubles inherit the real Runner
   (`test_every_runner_of_the_tests_is_the_real_runner`).

## 9. Rules worth making executable

1. **A reverse list for `mutating=`.**
   - Every call of `runner.run/pipe` without `mutating=True` must be from a list of purely reading commands. There are 66
     such calls of 133 now.
   - All of them read, except `mount -o` in `target.py:99`. The backup disk is probably opened in a dry run too, but I
     did not read that code.
   - The present test knows eight prefixes (`test_architecture.py:163-165`). A new `cp` or `chown` without the flag it
     will not catch, and the reverse list will.
2. **A table of big writes** (`btrfs receive`, `btrbk`, `cp -a`, `tar -x`, `rpm-ostree`, `flatpak install`,
   `ostree admin deploy`) with a column "checked, said or not needed", and a ban on `check=False` without a call of the
   recognition of "the disk is full". It fails on a new big write without a row.
3. **`du -sb` is built in one module only**, a row in the table of owners of E.10.
4. **A class "changes what the system boots from"** in `destructive_commands`.
5. **A map "changed module to VM tests"** from the rule of E.20, so as not to look for it with `grep -l` by hand.

## 10. Limits

- The history covers 29 days and 145 commits, less than a month. Pairs that change together are weak evidence; no
  finding stands on them alone.
- `deps.py` sees static imports. The development zone has one dynamic one (`tools/environment.py:185`). `boundaries.py`
  does not see commands built on the fly: the argv of the backup is built in code (`<computed>`). The two hooks are
  counted twice because I gave both `tools` and `tools/hooks`; this does not affect the conclusions.
- The checks of the flags `mutating` and `check=False` were made with two small AST scripts in the scratchpad of the
  session (`/tmp/claude-1000/s/818827920024/scratchpad/arch/runcalls.py` and `nocheck.py`; the raw outputs of the other
  scripts are in the same directory, not in the project, and a reboot may clear them). They count the calls with a list
  literal as the first argument.
- The tests of the development zone were looked at only structurally (`deps.py`); coverage, mutants and the fuzzer were
  not run. The report of complexity was run in the form of the project, `--report`.
- The code was read in parts, within the focus, about 15 files. This is more than the "about 10" of the skill: the audit
  of space needs each place of a write.
- No VM was run. The behaviour on a real system comes only from the records of E.20 and the ADRs.
- The formats on the backup disk were judged only through E.2, E.22 and the tests.

Nothing in the project was changed by the pass. Which findings to take on, and in what order, is for the user to decide.
