---
id: ADR-0040
type: decision
status: accepted
decision-makers: [user]
tags: [cli]
---

# ADR-0040: How `list` shows the image of each snapshot

## Context and Problem Statement

The user asked (2026-11-26) that `list` show the image of each snapshot, the part of the discussion of ADR-0039
that it left undecided. How it is shown was the assistant's proposal; accepted by the user the same day
("принимаю ADR-0040").

## Considered Options

- In the table: the whole name (`ghcr.io/ublue-os/bazzite-nvidia-open`); the last part (chosen); the name of the
  system from a table of flagships.
- Its own column (chosen), or the name and the version in one.

## Decision Outcome

- **The table gives the last part of the name**, in a column `IMAGE` before `VERSION`, as wide as the longest: the
  whole name makes a row of about 110 characters, and two images of one system differ in the last part
  (`bazzite`, `bazzite-nvidia-open`). Two images of the same last part from two registries cannot be told apart in
  the table; `--json` gives the whole name for that.
- **No table of systems**: the name comes from the recorded reference (`parsers.image_name`), as for every other
  image (E.10, ask the target).
- **`image` is a new field of `--json`**, beside `image_version`, which keeps its name and meaning.

### Confirmation

`tests/test_snapshots.py::ListCommandTests.test_a_table_with_the_image_its_version_and_the_location`,
`tests/test_snapshots.py::ImageTests.test_each_snapshot_says_its_own_image`.

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: supporting; how: own (needs its own).
- The width of a row; its prior art, M16 (ADR-0068).

## More Information

ADR-0039; E.17.
