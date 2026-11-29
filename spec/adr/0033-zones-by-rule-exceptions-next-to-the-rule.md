---
id: ADR-0033
type: decision
status: accepted
decision-makers: [user]
tags: [development, zones, meta]
amends: ADR-0032
---

# ADR-0033: The zone of a test file comes from a rule; exceptions stay next to their rule

## Context and Problem Statement

ADR-0032 assigns every test file to a zone by a table, so every new file needs a row. The zone of nearly every file
follows from its name: `test_<module>.py` tests a module of the program, `test_<tool>.py` a tool of development. The
assistant had also proposed to move the lists of exceptions that live in the tests (`fuzz.EXEMPT`,
`BAZZITE_ALLOWED`, `HIDDEN_COMMANDS`, `GLOBAL_OPTIONS`, `NOT_CODE`) into the spec (2026-11-26).

## Considered Options

1. A table of all test files (ADR-0032 as written).
2. A rule, with a table of the files it cannot place (chosen for the zones).
3. Every list of exceptions as a table of the spec, read by its test (not chosen).

## Decision Outcome

The zone of a test file comes from a rule; E.15 lists only the files the rule cannot place, and a test fails on a
file that neither the rule nor the list places, on a listed file the rule already places, and on a listed file that
does not exist. The lists of exceptions stay in the code next to the rule they belong to, each entry with its reason,
as ArchUnit's violation store, ruff's `per-file-ignores` and import-linter's `ignore_imports` keep theirs; the spec
names the list by its name (`fuzz.EXEMPT`), which `test_spec` checks.

### Why option 3 was not chosen

The place of such a list is already one (the file next to the rule) and holds the reasons; a copy in prose would need
a parser and adds a level between the rule and its exceptions, for little gain (user, 2026-11-26, after a comparison
with the practice of other projects).

### Confirmation

`tests/test_zones.py::EveryTestFileHasAZone` (placed once, no needless row, no row of a missing file); the
names of the lists of exceptions in E.15 are checked by `tests/test_spec.py::References`.

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: supporting; how: prior art.
- ArchUnit's violation store, ruff's `per-file-ignores`, import-linter (named in this record).
