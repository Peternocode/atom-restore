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

Pending: step 3 of M10 (10.2) writes the test.
