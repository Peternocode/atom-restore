---
id: ADR-0103
type: decision
status: accepted
decision-makers: [user]
tags: [restore, data-safety]
revisit-when: the user reads it; or a newer Bazzite changes greenboot or bootc
amends: []
---

# ADR-0103: The way back from a failed boot is greenboot's own

## Context and Problem Statement

ADR-0066 asks for a way back that works by itself. greenboot is on Bazzite; its rollback works for a staged
deployment when `/sysroot/ostree/bootc` exists (ADR-0102).

## Considered Options

1. greenboot as it is; the restore stages its deployment (chosen).
2. A script of the program in `red.d` that rolls back: first proposed here, from the wrong reading of the failure.
3. A unit of the program that counts boots and checks by itself.

## Decision Outcome

Option 1, a choice of the assistant (2026-12-05). Its bugs are not worked around (the user, 2026-12-05: not to
concentrate on patching what upstream fixes), and it is not the only way back (ADR-0104). Not designed yet: the checks, where `/etc` is written, the undo of
the exchange of `var`, the report.

### Consequences

- Good: no way back of the program's own to keep working.
- Bad: depends on greenboot and bootc of the image; on an image with bootc #2687 the automatic rollback fails.

### Confirmation

Pending: no code; the step 2 of 10.7.

## Prior art

- Why: core; how: prior art.
- greenboot: `required.d` checks, a boot counter in GRUB, rollback. Taken: all.
- bootc [#2687](https://github.com/bootc-dev/bootc/issues/2687): the missing directory and its workaround (`mkdir`).
  Not taken: a patch of an upstream bug.

## More Information

ADR-0066, ADR-0102; 10.7.
