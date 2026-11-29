---
id: ADR-0032
type: decision
status: accepted
decision-makers: [user]
tags: [development, zones]
amended_by: ADR-0033
---

# ADR-0032: The test files are assigned to the zones, and counted by zone

## Context and Problem Statement

The zones of 4.3 (ADR-0016) had no counterpart in the tests: all of `tests/` was run and reported as one number
("931 tests passed"), which hid that development has about 24 tests and the formats on the disk about 20, part of
them inside the test files of modules. Nothing said which zone a new test file belongs to (user, 2026-11-26).

## Considered Options

1. Directories per zone: breaks the rule that the test of `x.py` is `tests/test_x.py` (E.15).
2. A table of zone and test files, checked by a test, and counts per zone (chosen).

## Decision Outcome

E.15 gets a table that assigns every test file (and the fuzzer rows of the disk readers) to a zone; a test fails on a
file in no zone or in two; the hook and the reports print the counts per zone.

### Confirmation

`tests/test_zones.py::EveryTestFileHasAZone`; the counts are printed by the hook (`tools/zones.py`).

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: supporting; how: own (needs its own).
- The zones of 4.3.
