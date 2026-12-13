---
id: ADR-0141
type: decision
status: accepted
decision-makers: [user]
tags: [disk, cli, safety]
revisit-when: a disk is adopted or removed by a yes that the person did not mean
---

# ADR-0141: `disk adopt` and `disk remove` ask yes or no, and `disk adopt` says what another system loses

## Context and Problem Statement

Both asked for the disk's name to be typed. On 2026-12-14 the user, at `disk adopt` on the restored system, asked why:
the step did not look dangerous. The screen said that the old key was lost with the old system, and only `--help` said
that a system still holding it can no longer open the disk.

## Considered Options

1. Keep the typed name and add the warning.
2. A yes/no question, and the warning on the screen (chosen).

## Decision Outcome

Decided by the user on 2026-12-14 ("да" to the explained proposal). `disk adopt` prints that a system with the old key
file can no longer open the disk, then asks `Replace the key of NAME?`; `disk remove` asks
`Remove NAME from this system?`. Both are the program's yes/no question without a default (ADR-0134); no terminal is no.
`disk enroll`, which formats, keeps its typed confirmation. Both steps are undone with the passphrase of the disk.

### Consequences

- Good: the reason to stop is on the screen; one yes/no for a step that can be undone.
- Bad: a `y` typed by habit replaces the key; a second system then needs `disk adopt` again, with the passphrase.

### Confirmation

`tests/test_disk.py::AdoptTests` (the warning before the question; no, an empty answer and no terminal leave the header),
`tests/test_disk.py::RemoveTests`; `vmtests/test_restore.py` answers the question of `disk adopt`.

## What it assumes of the system

That slot 0 keeps the passphrase, so that either step is undone by `disk adopt` again (5.2; `vmtests/test_restore.py`
shows the two slots after it).

## Prior art

Searched 2026-12-14. [clig.dev](https://clig.dev/): typing a name is for severe deletions (a whole application or
server); a change that is hard to undo gets an ordinary prompt. Taken: that scale. `cryptsetup luksKillSlot(8)`: a
remaining passphrase is asked, an extra confirmation only for the last key slot. Nothing else was looked at.
