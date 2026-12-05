---
id: ADR-0112
type: decision
status: proposed
decision-makers: []
tags: [restore]
amends: []
revisit-when: the user reads it; or M12, the first wait on a system that updates itself online
---

# ADR-0112: How the restore waits for a change the system makes by itself

## Context and Problem Statement

rpm-ostree makes one change at a time, and a fresh system online updates itself. 10.4 step 1 (agreed 2026-11-26) says
to wait with a message and a limit; the limit and the form were open. A second command while one runs fails with
`error: Transaction in progress`, `status --json` names the change in `transaction`, and `ostree admin` waits for its
own lock (VM, 2026-12-05).

## Considered Options

1. Stop the update service for the restore: names a service of one system (E.10), and leaves it stopped after a crash.
2. Wait while `transaction` is not null, and make the command again when it was refused as busy (chosen).

## Decision Outcome

Option 2, proposed: before `rebase`, `install`, `kargs` and the commands of step A0, wait, asking every 5 s, said once,
for at most 30 minutes, then stop with what to run; a refusal as busy is waited for and tried again, twice. A dry run
does not wait. After the reboot of phase A an update the system has staged is named in one line and asks for no other
reboot.

### Consequences

- Good: an update that downloads does not fail the restore.
- Bad: a download longer than 30 minutes stops the run; the same command goes on.

### Confirmation

`tests/test_restore_os.py` (four tests); the VM test of 10.4 step 4.

## Prior art

- Why: core; how: prior art.
- GNOME Software, rpm-ostree plugin ([wait for the transaction's end](https://mail.gnome.org/archives/commits-list/2022-May/msg06219.html)):
  waits, and waits again when the call is refused as busy. Taken: both (known from the search's summary of the commit).
- E.12: the program's own lock is asked every 2 s with a limit and says who holds it. Taken: the shape.
- The limit of 30 minutes has no source.

## More Information

E.21; 10.4 steps 1 and 4.
