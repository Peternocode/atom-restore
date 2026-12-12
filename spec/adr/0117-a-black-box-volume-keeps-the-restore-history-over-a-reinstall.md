---
id: ADR-0117
type: decision
status: accepted
decision-makers: [user]
tags: [restore, log, debug]
amended_by: ADR-0126
revisit-when: the first restore that ends in a reinstall with a black box present; or a volume that cannot be mounted without a secret is wanted
---

# ADR-0117: A black box volume keeps the history of a restore over a reinstall

## Context and Problem Statement

The history of a restore (`state.json`, `run.log` of ADR-0116, `outcome.json`, the difference files) lives in
`<pool>/.atom-restore-restore/` on the system's pool (7.2). A reinstall of the system takes it away: in Q41 the state
of the failed run was gone with the reinstall, and the failure could not be looked into. The backup disk cannot hold it:
the restore opens it read-only (`cryptsetup open --readonly`, E.21) so that it cannot damage the backup, and closes it
when the run ends.

## Decision Outcome

Decided by the user on 2026-12-12: each part below was agreed in the dialogue; the wording is the assistant's.

1. **The volume**: a filesystem with the label `atom-restore-blackbox`, anywhere the person puts it: a flash drive, a
   partition of an internal or of the backup disk (a partition of its own, not the backup's), a second disk. The
   program does not partition or format it.
2. **Off by default**, on with `config set blackbox on`. When it is switched on the program says what goes there: the
   history of the run, with the names of files of this system, and that the volume is not encrypted.
3. **What is written**: a copy of the run's directory, into a folder with the date of the run, after each step and
   always before a reboot (A6, B9), so what a failure inside the boot leaves is the last copy (Q41); and at the end.
4. **Mounting**: a mounted volume with that label is used as it is; otherwise it is mounted by the program when it can
   be without a secret. A LUKS volume is used only when it is already open and mounted (by the file manager or by hand).
5. **Never a reason to stop**: no volume, a volume that is full or read-only, a failed copy: said once, the restore goes on.
6. **The backup disk is unchanged**: still opened read-only; nothing of this is written on it.

### Consequences

- Good: the history of a failed run survives a reinstall, with no change to the format of the backup disk and none to
  its read-only rule; one setting; no partitioning in the program.
- Bad: the person must provide the volume; the copy after each step costs a little time; an unencrypted volume holds
  the names of files of the system.

### Confirmation

Pending: the code; tests of the setting, of the choice of the volume by label, of the copy before a reboot, of each failure of 5.
A VM test with a second disk of that label: the history is on it after a restore, and after the system disk is replaced.

## What it assumes of the system

- That a filesystem with a label can be found and mounted by `findmnt -S LABEL=` / `mount LABEL=`: not checked on a
  recorded system.
- That the volume is writable while the restore runs and when the reboot comes: a copy before the reboot is written and
  flushed (`sync`); not checked.
- That the volume is not taken by another program meanwhile (the file manager mounts a flash drive by itself under
  `/run/media/<user>/`): a mounted volume is used as it is.

## Prior art

- Why: supporting; how: prior art.
- **pstore / ramoops** ([kernel docs](https://docs.kernel.org/6.19/admin-guide/ramoops.html)): the record of an oops is
  kept where a restart does not erase it (reserved RAM), read after the boot as files. Taken: the idea of writing
  while the work goes on, so that the last record is what a failure leaves. Not taken: RAM that must survive a
  reset; a restore that reinstalls the system needs a disk.
- **Anaconda**: saving the logs to removable media after a failure: not checked; to be looked at before the code.
- **apt, dnf**: see ADR-0116 (the log beside the work).

## More Information

ADR-0116 (the log of the run), Q41, Q43, Q45; 7.2, E.21 (the read-only disk), 5.1 (`config set`).
