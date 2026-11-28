# M17: tasks

Agreed 2026-11-29 (user, ADR-0073). A step is marked **Done** with its date when what it records is committed.

1. **The modules.** Each module of `src/smartsnap/` gets one source, never none (an empty one is what "undefined" is
   for a value): `core` (a decision of the user, its record), `dependency` (a tool of the image or a package, taken
   whole), `prior art` (written after a model, the record's section `## Prior art`, ADR-0067) or `own` (no model:
   what was searched, or why the project needs its own). Proposed by the assistant, to be decided in the step: the
   values above, the source kept where the modules are listed (E.10), a test that fails on an empty source and does
   not judge the code, and the candidates found so far for a dependency (`rsync -n -a -HAX --itemize-changes` for the
   comparisons of `compare` and `fstree`, `du -sx` for `fstree.allocated`, tomlkit for `config_edit`).
2. **The machine-readable parts of the spec.** The ten places that the tests read as data (the module table and the
   owners of E.10, the rules of E.23, the steps of 7, the index of the spec, the synopsis and the exit codes of 8,
   E.8, E.22, the limits of E.15 and 9): for each, who writes it and who reads it, its prior art (FIT and
   Concordion: a table of a document run as a test; doctest and MyST: a machine block inside the document; OpenAPI
   and Linguist: the data as the source and the document generated), and the form chosen. The user's first view
   (2026-11-29, not final): the data as the source, the view for people generated from it.
3. **The order after it** (proposed): the review of the architecture with the inventory as its input, then the
   rewrites as items of the plan, the risky ones (`config_edit`, the comparison of `var`) before M12. The records
   ADR-0069 to ADR-0072 are answered after the inventory.
