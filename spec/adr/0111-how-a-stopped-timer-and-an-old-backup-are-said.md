---
id: ADR-0111
type: decision
status: proposed
decision-makers: []
tags: [backup, cli]
amends: []
revisit-when: the user reads it; or M12, the first use of these lines on the working machine
---

# ADR-0111: How a stopped timer and an old backup are said

## Context and Problem Statement

ADR-0109 asks for the state and the result, not the setting. The form of it was chosen while the timers were fixed,
and the user has not seen it; the accepted records are ADR-0109 (the requirements) and ADR-0110 (the units and the
file that holds the backups).

## Considered Options

1. Only the timers fixed; `status` and `install` as they were.
2. The outcome said by the commands a person already runs (chosen, carried out).
3. One more check started at a login or by a unit that is not a timer: a warning with nobody asking.

## Decision Outcome

Option 2, proposed:

- `status` writes `enabled, NOT running` for a timer that is enabled and not active.
- `status` writes `OLD` for a disk whose last backup is older than `check.max_backup_age_days`, itself, because the
  check that says so runs by a timer.
- `check` reports a send timer that is enabled and not active.
- `install` starts an enabled timer that does not run, and fails when it still does not.
- README.txt of the disk gets the section "work on this disk by hand" (9.2 said it had the two commands; it had not).

### Consequences

- Good: no new unit; seen by whoever looks.
- Bad: with all timers stopped nothing warns until a person runs `status`; option 3 stays open.

### Confirmation

`tests/test_status.py::OutcomeTests`, `tests/test_check.py::EnabledIsNotRunningTests`; `install` starting a stopped
timer has no test of its own.

## Prior art

- Why: core; how: own.
- `systemctl status` and `list-timers` show enabled and active apart: taken.
- A dead man's switch: ADR-0109. Not carried here: nothing warns unasked.
- No search was made for how backup programs word an old backup.

## More Information

2.1, E.17; ADR-0109, ADR-0110.
