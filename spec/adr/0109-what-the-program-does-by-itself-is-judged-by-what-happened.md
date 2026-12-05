---
id: ADR-0109
type: decision
status: accepted
decision-makers: [user]
tags: [program, backup, tests, vision]
amends: []
---

# ADR-0109: What the program does by itself is judged by what happened

## Context and Problem Statement

The timers did not start after a reboot (10.4, 2026-12-05). Their units had been moved to `/usr/local` to make one
property work, and no other was shown again; every test looked at the system right after `install`; the check that
warns of an old backup ran by one of the dead timers; `status` said `enabled`. The user asked what could be required
from it.

## Considered Options

1. Fix the defect only.
2. Four requirements (chosen).

## Decision Outcome

Option 2, the four of 2.1, proposed by the assistant and accepted by the user ("да, записывай", 2026-12-05). The first
widens rule 3 of ADR-0106 from the restore to the program.

### Consequences

- Good: a mechanism that silently does nothing is seen.
- Bad: tests with a reboot take minutes; the fourth rests on whoever writes the record.

### Confirmation

1 to 3: `tests/test_status.py::OutcomeTests`, `tests/test_check.py::EnabledIsNotRunningTests`, `vmtests/test_hands_off.py` (the
timers after a reboot). 4: no check.

## Prior art

- Why: core; how: prior art.
- A dead man's switch, [deadcheck](https://github.com/adamdecaf/deadcheck): the alarm is for a success that did not
  arrive. Taken: that. Not: a watcher outside the machine, there is no network (E.15).
- Debian autopkgtest, [nginx](https://sources.debian.org/src/nginx/1.28.2-3/debian/tests/reboot): a service checked
  after a reboot. Taken: that.
- systemd.unit(5): `/usr/local` on a separate file system must not hold configuration. The warning that was missed.
- For the fourth no model was looked up beyond one search that found none.

## More Information

ADR-0066, ADR-0105, ADR-0106; E.8; 10.4.
