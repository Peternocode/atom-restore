---
id: ADR-0119
type: decision
status: accepted
decision-makers: [user]
tags: [restore, cli, continuation]
revisit-when: a person abandons a restore after an exchange of B5 or B7 and finds the system in a state the lines did not describe
---

# ADR-0119: A restore that will not be continued is abandoned by a command

## Context and Problem Statement

The continuation (E.21) is removed only when phase C ends (C6), or by a run that finds the restore finished. Any other
end leaves the entry in `/etc/xdg/autostart`, and the terminal opens at every login: the person declined a plan,
closed the terminal, detached the backup disk (the continuation needs it, so the command fails), or used the way back
(ADR-0106) and does not want to go on. The only way out now is `rm` of the entry by hand, which the program never
says. ADR-0118 writes the entry from the start of the run, so every stopped run is such a case.

## Decision Outcome

Decided by the user on 2026-12-12: the command ("давай --abandon"), and, confirmed with "да", the refusal in the middle of an
exchange and the move of the directory to `.abandoned-<time>`. The wording and the form are the assistant's.

1. **`restore system --abandon`** (root): no backup disk, no passphrase. It
   - prints what the recorded steps changed on this system and the lines that take it back (ADR-0108,
     `wayback.return_lines`): abandoning does not undo anything;
   - asks once, `Abandon this restore? The changes made stay.` (the template of section 8);
   - removes the entry of the continuation of the booted deployment and the copy of the tool in the pool;
   - moves the restore's directory of the pool to `.atom-restore-restore.abandoned-<time>`: `state.json`, `run.log`
     and the difference files stay to be read, and a new `restore system` starts clean (it no longer meets "a
     restore is in progress, move it away").
2. **The failures name it**: when the continuation cannot open the backup disk (not found, wrong passphrase three
   times), and when the check after a reboot stops the run (`verify_a6`, B9: the booted system lacks what the
   restore staged or exchanged, as when the copy of A0 booted after A6, Q41), the last line says
   `to stop this restore: sudo atom-restore restore system --abandon`.
3. **Not in the middle of an exchange**: the exchange records `exchange_home` or `exchange_var` in `state.json` before
   anything moves (`progress.exchange_step`, E.21); when that key is there and the step (B5, B7) is not recorded as
   done, the exchange may be cut in two (the move made, the old one not yet renamed), and `--abandon` refuses and says
   to run the same command again to finish it (read from the code, 2026-12-12).
4. **The entry of another deployment** (the copy of A0, ADR-0118) is not touched: its command finds the directory
   moved and says "no restore in progress".

### Consequences

- Good: the person can stop at any point with one command that says what stays; the terminal at every login ends.
- Bad: a restore stopped after A or B leaves a system part-way (a staged deployment, an exchanged `var`); the lines say
  so, the command does not fix it.

### Confirmation

`tests/test_restore_abandon.py` (the removal of the entry and the tool, the move of the directory, the refusal in an exchange,
an unreadable record, the lines printed, the hint of the check after a reboot). Done on 2026-12-12; `vmtests/test_abandon.py::AbandonTest` (2026-12-12, 302 s): after phase A the pinned copy is taken in the boot menu as printed,
`--abandon` removes the entry and the tool, keeps `state.json` and `run.log` aside, and the next call says there is nothing to abandon.
`tests/test_restore_system.py::HintOfTheDiskThatCannotBeOpenedTests`: the hint after a disk that cannot be opened, only when a restore is recorded. Pending: the login terminal after an abandon is not driven.

## What it assumes of the system

- That the pool top level is writable when `--abandon` runs: it is the system's own pool, mounted by the fstab line
  (E.21); not checked after a rollback to the copy.
- That the entry is in the booted deployment only (ADR-0118): seen on the host, 2026-12-12.
- That a part-way restore can be left (a staged deployment boots at the next boot): `rpm-ostree` stages it, and the
  lines of the way back already say how to drop it (ADR-0108); not checked for each step.

## Prior art

- Why: supporting; how: prior art.
- **git** (`rebase --abort`, `merge --abort`): a command by name that ends an operation recorded on disk and clears
  its state. Taken: the shape. Not taken: restoring the earlier state, which git can and a restore of the system
  cannot (the copy of A0 and the lines of the way back are what is left of that).
- **rpm-ostree** (`cancel`, `cleanup`): a command that drops what is staged: not checked; to be read before the code.
- **apt / dpkg** (`dpkg --configure -a` after an interrupted run): a state left part-way and a named command that
  finishes it; the opposite way out. Not checked in detail.

## More Information

ADR-0118 (the entry from the start), ADR-0116 (the log kept), ADR-0108 (the lines of the way back), ADR-0106;
7.2, E.21; section 8 (the template of choices).
