---
id: ADR-0056
type: finding
status: proposed
decision-makers: []
tags: [spec, experiment]
revisit-when: the user reads it; or ADR-0047 is revisited
---

# ADR-0056: H6 was measured with its pointers already in place

## Context and Problem Statement

ADR-0047 (H6) supposes that a module whose docstring names its note gets its note read before it is changed more
often. When the test of that change was written (2026-11-27), 23 of the 24 modules of the table of notes already named
their note at the top of their docstring; `lock` lacked E.12, `snapshot` E.18 and `send` E.22. The baseline of
ADR-0047 (26 of 83 changed modules, 31 %, changed before their note was read) was therefore measured with the pointers
there.

## Decision Outcome

A finding, for the user: the pointer in the code does not by itself lead the agent to the note; the change of H6 now
only keeps the pointers from going missing (`tests/test_spec.py::ModulesNameTheirNotes`). What would change the
reading is something that acts when the module is changed: the hook of H7 (ADR-0051, deferred), whose condition of
revisit is the result of H6. Proposed: keep ADR-0047 running as a measure of the misses, and revisit H7 on its 20
sessions, as written.

### Confirmation

No check: a finding.

## More Information

ADR-0047, ADR-0051; 10.6.
