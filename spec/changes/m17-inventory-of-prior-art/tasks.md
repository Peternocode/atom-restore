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
2. **The architectural decisions.** The D of 1.2 and the records of type `decision` by the same axes. The models
   named from knowledge, each to be checked by a search: the three-way merge of `/etc` by ostree (the restore of
   `/etc` by `config-diff`); the atomic exchange of A/B updates and `renameat2(RENAME_EXCHANGE)` (D7, the exchange of
   subvolumes); checkpoint and restart (the restore that continues after a reboot); `terraform plan` and `apply`
   (planned, confirmed, applied); the system exclusions of Time Machine, `StdExclusions.plist` (the list of
   differences); VMware's moved or copied (the identity, ADR-0072); the subvolume layouts of Timeshift and snapper
   (D4); greenboot and A/B updates (ADR-0066, M15); import-linter and ArchUnit (the table of imports of E.10 and
   `test_architecture`, a candidate dependency of the development zone). **The user's:** whether every
   architectural record gets the section `## Prior art` of ADR-0067, which now holds for the records tagged `cli`.
3. **The machine-readable parts of the spec.** The ten places that the tests read as data (the module table and the
   owners of E.10, the rules of E.23, the steps of 7, the index of the spec, the synopsis and the exit codes of 8,
   E.8, E.22, the limits of E.15 and 9): for each, who writes it and who reads it, its prior art (FIT and
   Concordion: a table of a document run as a test; doctest and MyST: a machine block inside the document; OpenAPI
   and Linguist: the data as the source and the document generated), and the form chosen. The user's first view
   (2026-11-29, not final): the data as the source, the view for people generated from it.
4. **The order after it** (proposed): the review of the architecture with the inventory as its input, then the
   rewrites as items of the plan, the risky ones (`config_edit`, the comparison of `var`) before M12. The records
   ADR-0069 to ADR-0072 are answered after the inventory.
