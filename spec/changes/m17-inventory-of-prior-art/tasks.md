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
   - **The sign of a part to look at again:** `supporting` or `generic` made as `own`. `core` made as `own` is
     expected: it is the value. Proposed (ADR-0075, not answered): `generic` made as `own`, and any part whose
     source names a candidate; step 1 marks both, so that the answer changes no value.
   - The prior art of these rules, checked by a search (ADR-0075): the subdomains of strategic DDD, the axis of
     evolution of Wardley maps, CycloneDX `pedigree`, the fitness functions of *Building Evolutionary
     Architectures*; the test of step 1 is an atomic, triggered fitness function.
   - **The search** (agreed 2026-11-29, user): `WebSearch` in its standard mode first; the agent `web-fetch` only for
     a quotation; `deep-research` at most once, for a survey of the whole inventory.
   - **Done 2026-11-29.**
1. **The modules.** Each module of `src/smartsnap/` by the two axes of step 0, one row per part, in the table "The
   source of each module" of E.10, held by `test_architecture.SourcesOfModules` (where and the test: ADR-0076,
   proposed). What the values show, the parts to look at again by both forms of the sign and the models still to
   check: `inventory.md`. **Done 2026-11-29.**
2. **The architectural decisions.** The D of section 1, the older decisions the plan names and the records of type
   `decision` that are not rejected, by the same axes, with the models of the plan checked by a search:
   `decisions.md`. **The user's:** whether every architectural record gets the section `## Prior art` of ADR-0067
   (options and the assistant's proposal: ADR-0077); until then no test reads `decisions.md`. **Done 2026-11-29.**
3. **The machine-readable parts of the spec.** Each place that a test reads as data: who writes it, who reads it,
   which side holds the fact, its prior art and the proposed form (`forms.md`, ADR-0078, proposed). A rule for the
   code stays a table read by a test (FIT); an approved output stays (approval testing); a copy of a fact of the code
   is where the user's first view applies. **The user's:** question 1 of `forms.md`, whether a table of the spec may
   be generated from the code with a check of staleness (cog). **Done 2026-11-29.**
4. **The order after it** (proposed, written 2026-11-29 from what steps 1 to 3 found; not started): the answers of
   the user to ADR-0075, ADR-0077 and ADR-0078 question 1; then the review of the architecture with the inventory as
   its input; then the rewrites as items of the plan, the risky ones before M12. The candidates the inventory gives
   the review, by risk: the comparisons of trees (`fstree`, `compare`) against `rsync -n -a -HAX --itemize-changes`;
   the edits of TOML (`config_edit`) against tomlkit; the questions to btrfs (`parsers`, `context`) against
   python-btrfs (its licence, Q27); the check of fstab (`restore_system`) against `findmnt --verify`; in the
   development zone, the table of imports against import-linter. The records ADR-0069 to ADR-0072 are answered after
   the inventory.
