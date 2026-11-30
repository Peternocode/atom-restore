# M13: delta

One file per section of the spec that M13 rewrites or adds, named by the section (`7.6.md`, `E.23.md`), holding the
whole new text of that section, not a patch of it (rule 8 of `spec/README.md`).

A delta waits here while the code it describes is not written. It moves into its place in the spec in the commit
that carries that code out, because the spec is the current state (rule 7) and the code names only sections that
exist in it (`test_spec.py`). When the last task is done this folder is empty of deltas and moves to
`history/changes/`.
