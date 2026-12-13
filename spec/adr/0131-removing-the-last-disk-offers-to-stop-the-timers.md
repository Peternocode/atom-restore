---
id: ADR-0131
type: decision
status: accepted
decision-makers: [user]
tags: [disk, timers, install]
revisit-when: a person reports the timers stopped by a removal they did not mean, or the timers become per disk
---

# ADR-0131: Removing the last disk offers to stop the timers

## Context and Problem Statement

The user asked (2026-12-13) whether the program could remove the timers of a backup by itself when it finds no backup
partition on the connected disk, and said the black box should stay. The timers (`atom-restore-send.timer`,
`atom-restore-check.timer`) belong to no disk (5.5); `disk remove` took out the disk's rule, key and entries and left
the timers running with nothing to do (5.2, step 4).

## Decision Outcome

Not an automatic removal on "the partition was not found": a disk that is not seen is the usual state (unplugged), and
a reformatted disk is not told from it (its UUID changed), while `disk remove` destroys the key file (5.2: confirmed by
typing the name). Instead, `disk remove`, when the disk removed was the last enrolled, asks once
`Stop the timers that have nothing to do now (...)?` (`[y/N]`); yes runs `systemctl disable --now` on the timers that are
enabled and says that `sudo atom-restore install` turns them on again after `disk enroll`. No terminal or no answer: they
stay. The black box (`blackbox.py`) is not touched.

### Confirmation

`tests/test_disk.py::RemoveTests` (stopped on yes; stay on no, when not enabled, or when a disk is left).

## What it assumes of the system

The timers' unit files are the program's own in `/etc` (5.5), so `disable --now` takes effect (a unit of a package under
`/usr` is a case where disable is overridden, see the sources). `install` enables the timers that are not enabled
(`install.py`, `rest`). Not checked on a VM.

## Prior art

Searched 2026-12-13. `systemctl disable --now` is the one step that disables and stops a timer
([simplified.guide](https://www.simplified.guide/systemd/timer-remove),
[Arch forum](https://bbs.archlinux.org/viewtopic.php?id=254905)); a unit a package owns is disabled or masked, not deleted.
Not found: a known tool that stops a timer when its inputs are missing (packages stop units on their own removal, not on
absence of data). Taken: the explicit stop. Not taken: the automatic stop on absence.
