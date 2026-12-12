# atom-restore: rules for every session

- The spec is the directory `spec/`; it is the only source of decisions. Read `spec/README.md`, `spec/00-core.md` and `spec/10-plan.md`
  first, then the files the current step touches (the index says which). Do not read all of it.
- `history/smart-snap-report.en.md` is a historical journal, and `history/` holds what was taken out of the spec. If either
  disagrees with the spec, the spec is right.
- Old versions of the spec exist only in git history (`spec/README.md` says where). Do not read or use them as context unless the user asks.
- Current stage: section 10 of the spec (`spec/10-plan.md`): the milestone table; what is next: `tools/plan.py report` (10.1).
- Nothing an earlier build wrote or did is supported (ADR-0124, spec 2.2): no keeping, reading or migrating a replaced form.
- One decision, one place: a fact lives in one spec file and the others refer to it by section number (`spec/README.md`, rules for editing).
- Do not use sudo on the host. Commands that need root are run by the user, who pastes the output.
- Decision log: `spec/DECISIONS.md` and `spec/adr/` (ADR-0001). The spec says what is true now; a record says why and
  who decided. A choice the assistant makes while working, which the user has not answered, is written as a record with
  `status: proposed`; `accepted` or `rejected` with `decision-makers: [user]` only on the user's word; a "yes" to a decision explained is that word, so no second asking. A commit that
  records or carries out a decision ends with `Decision: ADR-NNNN` next to `Spec:` (the `commit-msg` hook warns when a
  change of a decision of the spec has none). `tools/decisions.py report` lists what is still `proposed`; the hook `SessionStart` prints
  `tools/decisions.py brief`, the open questions and the proposed records by number (ADR-0082).
- A difference or failure a check finds (a test, T-diff, a review) is sorted before it reaches the user: described
  by the spec or a decision record (also an amended one, or `history/`): name the section and fix the check; an
  artefact of the harness or the test: fix it; described nowhere: only this is a question to the user, with where it
  was looked for. The user does not decide twice what is already decided.
- Prior art comes before the code (ADR-0067): before writing the code of a new decision (a check, a tool, a
  mechanism, a behaviour), search how known tools do it, and write what is taken and what is not into the record's
  `## Prior art` first. An agreed "do it" is not a reason to skip the search.
- What a decision assumes of the system is written in its record under `## What it assumes of the system` (ADR-0113):
  each claim (a place, a tool, a state, an order) with how it was checked on a recorded system, or that it was not.
  Ask first: what else on this system acts on the same resource, and when is the resource available.
- Details fixed during implementation (unit file text, JSON schemas, wording) are written back into the spec (`spec/notes/`).
- Language: replies to the user in Russian; code, comments, configs, commands, files in English.
- Do not commit or push unless asked.
- A commit that implements or changes a decision of the spec names its sections in a trailer, in the block with
  `Co-Authored-By`: `Spec: 7.2, E.21` (since 2026-11-24; older commits have none). The commits of a section and the
  files they touched: `git log -E --grep='^Spec:.*\bE\.21\b' --stat`.

Run the unit tests (no root, standard library only):

    python3 -m unittest discover -s tests -v

Test layout and its rules: spec appendix E.15 (each shared double in one place: `tests/helpers.py`, or a module named for the system it models such as `tests/fresh_system.py`; a test of `x.py` goes into `tests/test_x.py`;
expected values come from the spec, a recording, or the test itself, never from the code under test).

Lint (development only, tools live in a venv, see E.15):

    tools/lint.sh                 # ruff, duplicate code, shellcheck, then a size and complexity report

Measure the tests (development only, report only; tools in the same venv, E.15):

    tools/measure.py coverage     # branch coverage of the unit tests
    tools/measure.py mutants      # mutation testing of the modules of data safety, then the survivors to look at
    tools/measure.py fuzz         # the readers of outside data on broken input (standard library only)

Property tests (Hypothesis, in the same venv; skipped without it, E.15):

    ~/.venvs/smartsnap-dev/bin/python -m unittest discover -s tests/prop -t tests

Before every commit the hook `tools/hooks/pre-commit` runs the unit tests, the property tests and the lint; set up once per clone with
`git config core.hooksPath tools/hooks`. Never commit with `--no-verify`.

VM tests (level 2, `python3 -m unittest discover -s vmtests -v`, 10 to 40 minutes): when to run which is the default in
spec E.20 ("When the VM tests run"); say which ran and why. `python3 tools/vm.py writes` shows what they wrote.
The runs use no network (E.15); what the VM tests take from outside is fetched once: `python3 tools/vm.py fetch`.
What the program needs of a system is derived and checked against each recorded system (E.5): after a new
command, module or language in the code or a new supported system, `python3 tools/environment.py record NAME`
for each VM base (`--image REF` for a system with no VM base, ADR-0092).

Code layout and its rules: spec appendix E.10. Source in `src/smartsnap/`; `./atom-restore` runs it in place.
Build the single-file tool that gets installed (zipapp, reproducible):

    python3 tools/build.py        # -> build/atom-restore
