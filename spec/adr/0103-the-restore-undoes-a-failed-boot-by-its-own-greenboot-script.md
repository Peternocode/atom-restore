---
id: ADR-0103
type: decision
status: proposed
decision-makers: []
tags: [restore, data-safety]
revisit-when: the user reads it; or a newer Bazzite changes greenboot or GRUB
amends: []
---

# ADR-0103: The restore undoes a failed boot by its own greenboot script

## Context and Problem Statement

ADR-0066 asks for a way back that works by itself. greenboot is on Bazzite, runs checks and reboots, but its own
rollback fails there (ADR-0102).

## Considered Options

1. greenboot as it is: observed not to bring the system back.
2. greenboot for the checks and the count, and a script of the program in `red.d` for the way back (chosen).
3. A unit of the program that counts boots and checks by itself: a second implementation of what greenboot does.

## Decision Outcome

Option 2, a choice of the assistant (2026-12-05, afk): at the last failed attempt the script makes the previous
deployment the default, clears `boot_counter` and reboots. Observed to work with no one at the machine (ADR-0102).
Not designed yet: the checks, where `/etc` is written so that the previous deployment is the fresh one, the undo of
the exchange of `var`, the report, the removal of the script after a good boot.

### Consequences

- Good: no layering, no counter of our own.
- Bad: the restored system reboots by itself; depends on greenboot and the GRUB script of the image, so a Bazzite
  update can change it.

### Confirmation

Pending: no code; the step 2 of 10.7.

## Prior art

- Why: core; how: prior art.
- greenboot: `required.d` checks, `red.d` run on a failure, a boot counter in GRUB (searched 2026-12-05). Taken: all
  three. Not taken: its rollback (fails here, ADR-0102).

## More Information

ADR-0066, ADR-0102; 10.7.
