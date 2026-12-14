---
id: ADR-0152
type: decision
status: accepted
decision-makers: [user]
tags: [history]
revisit-when: a reader of the history lacks a field, or a restart is missing from it
---

# ADR-0152: The history says that a run restarts, and keeps the fields it needs

## Context and Problem Statement

In the restore of 2026-12-14 the runs that restarted the computer have a start entry and no end entry: the end is
written after `systemctl reboot` returns, while the system goes down. The file of the history kept every field of a
journal entry, about 25, of which the program uses the cursor.

## Considered Options

1. An entry of its own before the restart, `PHASE=reboot` (chosen).
2. Ask for the restart after the end entry, out of the command.
3. Keep every field.
4. `journalctl --output-fields` (chosen).

## Decision Outcome

Options 1 and 4. The entry is written and copied to the black box before `systemctl reboot`; an end entry may follow.
The file keeps `MESSAGE`, `PRIORITY`, the fields `ATOM_RESTORE_*` of spec 5.6, and what `journalctl` prints by itself:
the cursor, the two times, the boot.

### Consequences

- Good: a restart is told apart from a run that was cut.
- Bad: a field added to the history later must be added to `history.KEPT`.

### Confirmation

`tests/test_continuation.py`, `tests/test_history.py`. No VM run of its own.

## What it assumes of the system

That `journalctl --output-fields` with `-o json` prints the cursor, both times and the boot by itself: seen on the
restored host, 2026-12-14.

## Prior art

`journalctl(1)`, `--output-fields`. For the restart not searched: systemd's own `shutdown` records are of the system,
not of a command.
