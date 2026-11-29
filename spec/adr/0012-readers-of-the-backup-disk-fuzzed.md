---
id: ADR-0012
type: decision
status: accepted
decision-makers: [user]
tags: [development, disk-format]
---

# ADR-0012: The readers of the backup disk are fuzzed

## Context and Problem Statement

What the backup disk holds is read after years, by a newer version of the tool, after a damaged write. Those readers
were not in the fuzzer (ADR-0011).

## Decision Outcome

`restore_etc.read_tar`, `bundle.open_bundle`, `parsers.parse_snapshot_name` and `snapshots.read_labels` become rows
of the fuzzer, seeded from the golden files of the disk format (step 3 of M10).

### Confirmation

`tests/test_architecture.py::FuzzedReaders.test_every_reader_has_a_row_or_a_reason` holds the rows; they run in
`tests/test_bundle.py::FuzzTests`, `tests/test_restore_etc.py::FuzzTests`, `tests/test_snapshots.py::FuzzTests` and
`tests/test_parsers.py::FuzzTests`, seeded from the golden files of `tests/test_disk_format.py`.

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: supporting; how: prior art.
- As ADR-0011.
