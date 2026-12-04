---
id: ADR-0097
type: decision
status: accepted
decision-makers: [user]
tags: [disk-format, program]
amends: [ADR-0087]
---

# ADR-0097: Format 1 of the bundle, the labels and the state is not read

## Context and Problem Statement

The program was renamed (E.10, ADR-0096), a clean break: no disk or system carries the new name with a file of
format 1, and the program no longer writes format 1, so its golden files could not be recorded again by the writers.

## Considered Options

1. Stop reading format 1; record format 2 only (chosen; the user, 2026-12-04, answering "1").
2. Record format 1 with the code of 2026-11-26 under the new name, and keep reading it.

## Decision Outcome

Option 1. The bundle, `savepoints.json` and `state.json` are read in format 2 only. The numbers are not renumbered.

### Confirmation

`tests/test_disk_format.py::Writers.test_the_numbers_are_those_of_the_golden_files`,
`tests/test_bundle.py::OpenBundleTests.test_another_format_is_refused`.

## Prior art

Searched 2026-12-04; nothing found on this case. ADR-0096 holds the prior art of a rename as a clean break.
