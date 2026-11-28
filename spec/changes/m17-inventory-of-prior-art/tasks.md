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
   - **The sign of a part to look at again:** `supporting` or `generic` made as `own`. `core` made as `own` is
     expected: it is the value.
   - The prior art of these rules, to be checked by a search before they are final (ADR-0067): the core, supporting
     and generic subdomains of DDD and its advice to build the core and take the generic; Wardley maps, the axis of
     evolution apart from the value; CycloneDX, a component's `pedigree` (its ancestors, variants and patches) for
     "written after a model"; the fitness functions of *Building Evolutionary Architectures* for a test that fails
     on an empty value and does not judge the code.
   - **The search** (agreed 2026-11-29, user): `WebSearch` in its standard mode first; the agent `web-fetch` only for
     a quotation; `deep-research` at most once, for a survey of the whole inventory.
1. **The modules.** Each module of `src/smartsnap/` by the two axes of step 0. The draft of one axis
   (`inventory.md`, 2026-11-29) is redone by them: it labelled `compare` and `capture` as core and so hid the own
   parts inside them, and it split `send` and `snapshot`, which serve the same decision. Candidates found so far for
   a dependency: `rsync -n -a -HAX --itemize-changes` for the comparisons of `compare` and `fstree` (rsync is in the
   image), `du -sx` for `fstree.allocated`, tomlkit for `config_edit` (pure Python, packed by 4.3). Proposed by the
   assistant, to be decided in the step: where the values are kept (with step 3) and the test that fails on an empty
   one.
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
