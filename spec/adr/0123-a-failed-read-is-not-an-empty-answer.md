---
id: ADR-0123
type: decision
status: accepted
decision-makers: [user]
tags: [restore, resume, tests]
revisit-when: a third read is found that takes its failure for an absence
---

# ADR-0123: A failed read is not an empty answer: absence is told from failure, and a failure stops the step

## Context and Problem Statement

The sweep of failing commands (ADR-0120, `tests/prop/test_restore_failures.py`, 2026-12-12) makes each distinct
command of the restore fail once. It found two reads whose failure is taken for "nothing there", so the run ends
with exit 0 in a state other than the uninterrupted run's, and no line says why (`FOUND` in that test):

1. `btrfs subvolume show <pool>/home` (and `var`): `context.subvolume_info` returns `None` for any non-zero exit.
   `progress.exchange_step` records `old: null` for B5 (B7 for `var`). After the exchange the old `home` is under
   `home.restored`; the check "is `home.restored` the old id" compares with `null` and does not match, so the old
   home is not renamed to `home.before-restore.<time>`; the verify compares `None` with the missing kept name and
   passes. The step is recorded as done; the lines of return (`wayback.return_lines`) name the kept path, which does
   not exist. Not checked: whether a later run removes `home.restored` as a staging name.
2. `flatpak remotes --system --columns=name` (C2, `restore_after.py:93`): the failed list is the empty set of remotes,
   so every application is "not configured here, not installed" and the phase ends with 0; `flatpak_switches` stays
   null.

The spec (7.2, "Verify each step") says a step is verified by its effect; it does not say what a read that fails
means. Searched in 06-restore.md, e21-restore-system.md, ADR-0014, ADR-0112, ADR-0121: nothing.

## Decision Outcome

Decided by the user on 2026-12-12 ("да", after the three answers were explained): the three answers, absence told by
the path, a failure stops the step. The code waits for the user's word. The wording is the assistant's.

1. **A read that can fail has three answers, not two**: there, absent, and could not be read. Absence is a fact
   (`os.path.lexists` of the path for a subvolume; the list of remotes is empty when the command succeeded and printed
   nothing). **Could not be read** stops the step with exit 3 and a line that names the command and the reason, and
   records nothing; the steps before it stay recorded and a rerun reads again.
2. **B5 and B7**: `subvolume_id` of a path that exists and whose `btrfs subvolume show` fails is "could not be read",
   not `None`; the exchange does not begin (nothing is recorded in `exchange_<name>`) and the run stops.
3. **C2**: a `flatpak remotes` that exits non-zero stops the step with the line; it is not "no remotes".
4. **The sweep**: the three rows of `FOUND` go out when the code is made; the sweep keeps checking every other
   read. A new read that takes its failure for absence is found by the sweep, not by a person.

### Consequences

- Good: a failed read cannot lead to a state recorded as done that is not; the person is told what failed.
- Bad: a stop in the case of a flaky read, where today the run goes on; the exit code of `btrfs subvolume show` for
  "absent" and for "not a subvolume" is 1 in both (not checked here), so absence is decided by the path, and a path
  that exists and is not a subvolume stays "could not be read" for B5 (right: it is not a state the restore knows).

### Confirmation

`tests/test_restore_system.py::PhaseBTests` (a failed read of `home` stops before the exchange), `tests/test_restore_after.py::PhaseCTests`
(a failed read of the remotes stops C2) and `tests/prop/test_restore_failures.py` (`FOUND` is empty, the sweep is green).
Done on 2026-12-12; `flatpak list` of C2 is read the same way, which the record did not say.

## What it assumes of the system

- That `btrfs subvolume show` exits non-zero both for a path that does not exist and for one that is not a
  subvolume: read from `context.subvolume_info`, which treats both alike; not run on the host for the exit code.
- That `flatpak remotes --system --columns=name` exits 0 with no output when no remote is configured: not checked on
  a system (the double prints nothing and exits 0).
- What else acts on the same resource: nothing in the run; an update running at the same time could fail a read:
  the stop is then the right answer.

## Prior art

- Why: supporting; how: prior art.
- Checked 2026-12-12 ([a guide on idempotent infrastructure](https://oneuptime.com/blog/post/2026-08-05-idempotent-infrastructure-partial-failure/view),
  practitioner writing, not a standard): an authorization failure must never be taken for "not found"; a not-found
  counts as converged only after the identifier is proved to be the intended object; some libraries fail loud by
  default. Taken: three answers, and a stop on the third. Not found: a standard that settles it.
- The same principle is that of `set -e` and of `Failure` in this program for `system_device` (`context.py`:
  "cannot tell the device ... from findmnt"): a read that cannot be made is an error, not a value.

## More Information

ADR-0014, ADR-0120, ADR-0121; 7.2, E.21 (B5, C2); `src/smartsnap/context.py`, `src/smartsnap/progress.py`,
`src/smartsnap/restore_after.py`; `tests/prop/test_restore_failures.py`.
