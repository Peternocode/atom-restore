# M17: tasks

Agreed 2026-11-29 (user, ADR-0073; the steps below as rewritten the same day, ADR-0074). A step is marked **Done**
with its date when what it records is committed.

0. **The rules of the inventory, with their own prior art** (agreed 2026-11-29, user). Every module and every
   architectural decision has two values, and neither is ever empty (an empty one is what "undefined" is for a value):
   - **why** (after the subdomains of strategic DDD): `core`, a decision of the user that makes the project what it
     is (a D of 1.2, a record with `decision-makers: [user]`); `supporting`, needed by the project and not what
     makes it; `generic`, a problem solved elsewhere.
   - **how**, per part of a module or of a decision (after the axis of evolution of Wardley maps: what is built and
     what is taken): `dependency` (a tool of the image or a package does it), `prior art` (written after a model,
     what is taken and what is not, ADR-0067), `own` (no model: what was searched, or why the project needs its
     own).
   - A value `prior art` names its model and how the part departs from it; a value `own` names what was searched,
     or why the project needs its own.
   - **The sign of a part to look at again** (ADR-0075): `generic` made as `own`, and any part whose source names
     a candidate. `supporting` made as `own` with nothing found, and `core` made as `own`, are expected.
   - The prior art of these rules, checked by a search (ADR-0075): the subdomains of strategic DDD, the axis of
     evolution of Wardley maps, CycloneDX `pedigree`, the fitness functions of *Building Evolutionary
     Architectures*; the test of step 1 is an atomic, triggered fitness function.
   - **The search** (agreed 2026-11-29, user): `WebSearch` in its standard mode first; the agent `web-fetch` only for
     a quotation; `deep-research` at most once, for a survey of the whole inventory.
   - **Done 2026-11-29.**
1. **The modules.** Each module of `src/smartsnap/` by the two axes of step 0, one entry per module and its parts,
   in `spec/data/sources.json` (E.10), held by `test_architecture.SourcesOfModules` (ADR-0076, ADR-0079). What the
   values show: `inventory.md`. **Done 2026-11-29.**
2. **The architectural decisions.** The D of section 1, the older decisions the plan names and the records of type
   `decision` that are not rejected, by the same axes, with the models of the plan checked by a search:
   `decisions.json`. **The user's:** whether every architectural record gets the section `## Prior art` of ADR-0067
   (ADR-0077): every one, an added section marked as found after the decision; the records carry their values.
   **Done 2026-11-29.**
3. **The machine-readable parts of the spec.** Each place that a test reads as data: who writes it, who reads it,
   which side holds the fact, and its form after the review: `forms.md`, `forms.json`. The form is decided by ADR-0079 (the
   project's own data is JSON); `config.toml` by ADR-0083 (Q31). **Done 2026-11-29.**
4. **The order after it** (proposed, written 2026-11-29 from what steps 1 to 3 found; not started): the answers of
   the user (ADR-0077, and Q31 by ADR-0083: done 2026-11-29); then **the owners of the policies** (below);
   then the review of the architecture with the inventory as its input (`review.md`, **done 2026-11-29**: six
   findings, F1 to F6, and a gap of the plan of ADR-0083); then the rewrites as items of the plan,
   the risky ones before M12 (**placed 2026-11-29**, ADR-0084, ADR-0085: F3, F4, F5 and ADR-0083 in step 6a of M13,
   F1 and F2 in M18, F6 before step 2 of M15; the comparison on `rsync` dropped). The candidates the inventory gives the review, by risk: the comparisons of trees (`fstree`, `compare`) against `rsync -n -a -HAX --itemize-changes`;
   the edits of TOML (`config_edit`), moot: replaced by the configuration as JSON (ADR-0083), with the bug of a
   hand edit that takes effect only after `install`; the questions to btrfs (`parsers`, `context`) against
   python-btrfs (its licence, Q27); the check of fstab (`restore_system`) against `findmnt --verify`; in the
   development zone, the table of imports against import-linter. The records ADR-0069 to ADR-0072 are answered after
   the inventory.
   - **The owners of the policies** (agreed 2026-11-29, user, after the finding of `inventory.md`, "The data the
     program keeps"): a lens that no step had. Each decision that holds for the whole program and is not a module
     (the formats, ADR-0079; the atomic write and the processes, E.10; the codes of exit and the errors, 8, E.10;
     the lock, E.10; the time in names; the path of the host): where it is written, its owner in the code, its
     copies with a verdict (a copy, or an exception with its reason), and what checks it (a test, a check of the AST,
     or none). The list comes from two sides: the rules of the spec, and the calls of the standard library that
     carry a decision, by module (a script over the AST, used for this step only). The working file is
     `policies.json` of this folder, made with `scan_policies.py`; the file goes with the folder to `history/`
     (ADR-0058), the script is removed then (git keeps it; ruff lints `spec/changes/`, not `history/`).
     What it found: `inventory.md`, "The owners of the policies". **Done 2026-11-29.**
   - What stays after the rewrites: one file of the spec with the owner of each policy (`spec/data/`), read by one
     test that replaces the three of today (`test_only_the_runner_starts_processes`,
     `test_toml_is_read_only_inside_a_function`, `test_the_code_names_bazzite_only_where_it_means_something`); E.10
     keeps why. Two guards of the oracle: every exception names its reason and its section or record (checked), and
     the hook `commit-msg` also reads `spec/data/` (today it reads `spec/*.md` and `spec/notes/*.md` only, so a
     change of a rule kept as data asks for no `Decision:`). Whether ruff's `banned-api` is the engine: the
     review (inventory.md).
   - **Before the folder goes to `history/`** (**done 2026-11-29**: under `decisions` in `spec/data/sources.json`, checked by
     `test_architecture.SourcesOfModules`; `scan_policies.py` removed): the values of the D of section 1 and of the four older decisions are
     only in `decisions.json` of this folder (ADR-0077); they get a place in the spec first.
