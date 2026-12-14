---
id: ADR-0151
type: decision
status: accepted
decision-makers: [user]
tags: [restore, log]
revisit-when: a pause of a restore cannot be placed from `run.log`
---

# ADR-0151: The log of a restore says when

## Context and Problem Statement

In the restore of the working machine (2026-12-14) the person saw pauses of minutes. `run.log` has a time only in the
header of a run, `state.json` only the end of a step, and the clock of the machine jumped by 12 hours: the pauses
could not be placed.

## Considered Options

1. A wall time on each line.
2. The seconds since the run started, monotonic, on each line (chosen).
3. Durations in `state.json`.

## Decision Outcome

Decided by the user on 2026-12-14 ("да" to the explained proposal). Each line of `run.log` starts with the seconds
since the run started, by the monotonic clock; the header keeps the wall time. Lines of the file only: a step begins,
a step is recorded, how long a copy to the black box took, what was typed at a question. The screen does not change.
The beginning of a step, proposed for `state.json`, is a line of the log instead: one place, no change of the format
of the state.

### Consequences

- Good: a pause shows between two lines, and work, copy and the wait for the person are apart.
- Bad: what is typed at a question is in the log and in the black box. A passphrase is not asked this way.

### Confirmation

`tests/test_progress.py::RunLogTests`.

## What it assumes of the system

Nothing beyond the monotonic clock of Python.

## Prior art

Searched 2026-12-14: `ts -s -m` of moreutils (each line stamped with the time since the start, by the monotonic
clock, which a set clock does not move). Taken. apt's `term.log` (ADR-0116) stamps only the start and the end. Not
searched further.
