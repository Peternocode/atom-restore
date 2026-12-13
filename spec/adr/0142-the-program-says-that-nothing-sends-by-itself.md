---
id: ADR-0142
type: decision
status: accepted
decision-makers: [user]
tags: [backup, cli, timers]
revisit-when: a person finds their backups stopped without having been told
---

# ADR-0142: The program says that nothing sends by itself

## Context and Problem Statement

On 2026-12-14 the user's restored system had no key of the backup disk and its timers off; nothing had said so since
the restore, whose printed steps the user never saw (Q43). The one check that names a disabled timer runs from a
timer.

## Decision Outcome

Decided by the user on 2026-12-14 ("да" to the three explained points). With a disk enrolled and the send timer not
enabled or not running, `status`, a `send` a person runs and `disk adopt` print the warning of `check` (5.2).

### Consequences

- Good: whoever runs one of these commands is told, with the command that fixes it.
- Bad: a person who runs nothing is still not told; someone who keeps the timer off on purpose reads it each time.

### Confirmation

`tests/test_send.py::TimerOffTests`, `tests/test_status.py::TimerOffTests`, `tests/test_disk.py::AdoptTimerOffTests`.

## What it assumes of the system

`systemctl is-enabled` and `is-active` answer for the program's own timer (as `check` and `status` already rely).

## Prior art

Searched 2026-12-14. No reminder of this kind after a restore was found in Time Machine or Déjà Dup. Déjà Dup offers a
schedule [after a backup made by hand](https://bugs.launchpad.net/deja-dup/+bug/514199): taken, the message comes with
what the person runs.
