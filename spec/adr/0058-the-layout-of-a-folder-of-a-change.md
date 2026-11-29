---
id: ADR-0058
type: decision
status: accepted
decision-makers: [user]
tags: [spec, experiment]
amends: ADR-0048
---

# ADR-0058: The layout of a folder of a change

## Context and Problem Statement

ADR-0048 (experiment H3) keeps M13 as one folder of a change, as OpenSpec does, and does not say what is in the
folder, where it lives, or when its text goes into the spec. The assistant proposed a layout on 2026-11-28.

## Considered Options

1. The deltas merge into the spec only when the milestone ends, as OpenSpec archives a change.
2. Each delta merges in the commit that writes its code; the folder is archived when the last task is done (chosen).

## Decision Outcome

The layout the assistant proposed ("да"): `spec/changes/<name>/` with `proposal.md` (why, what changes and what
does not), `tasks.md` (the steps, moved out of 10, and their state) and `delta/` (one file per section rewritten or
added, holding its whole new text); 10 keeps a pointer; when the milestone is done the folder moves to
`history/changes/`. The folder is not part of the spec: the tests of `test_spec.py` read `spec/` and `spec/notes/`
only, so a delta may hold a heading that the spec also has.

The time of the merge is option 2, not the end of the milestone the proposal named: the spec is the current state
(rule 7 of `spec/README.md`, ADR-0044), and `test_spec.py` fails when the code names a section the spec does not
have, so a note such as E.23 has to be in the spec as soon as its module is.

### Confirmation

No check: a layout of files; the metric of H3 is in ADR-0048.

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: generic; how: prior art.
- OpenSpec's `changes/` with proposal, tasks and deltas (named in this record).

## More Information

ADR-0048, ADR-0044, 10.5, `spec/changes/m13-list-of-differences/`.
