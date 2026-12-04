---
id: ADR-0034
type: decision
status: accepted
decision-makers: [user]
tags: [development, disk-format]
amended_by: [ADR-0059, ADR-0098]
---

# ADR-0034: The golden files of a format are frozen, and the user sees them once

## Context and Problem Statement

The golden files of `tests/fixtures/disk-format-1/` (E.2) are the one root of the tests that the code under test
produced. Other projects keep one directory per format version and never regenerate the old ones (anda_db, Vortex RFC
0023, ModelVault, SQLite `backcompat.test`); the known risk is the blind update of a golden file to make a test pass,
and a first snapshot that was wrong. Their protection is a person reading the diff; here the one who would read it is
the assistant, who could also have rewritten it.

## Decision Outcome

A test fails when a file of a `disk-format-<n>/` directory changed after the commit that added it, or was removed.
The user is shown the golden files of format 1 once, to check that the first snapshot is right.

### Confirmation

`tests/test_disk_format.py::Frozen`. The user is shown the golden files of format 1 in the report that closes
M10.

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: supporting; how: prior art.
- Golden and snapshot tests (to check); a format number (E.2).
