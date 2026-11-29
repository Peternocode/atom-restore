---
id: ADR-0005
type: decision
status: proposed
decision-makers: [user]
tags: [program, deferred]
revisit-when: a change of B1-B5 or of the exchange of the live home has to touch the rest of restore_system, or restore_system gains another phase
---

# ADR-0005: Moving phase B of the home out of restore_system

## Context and Problem Statement

The architecture review of 2026-11-26 noted that `restore_system` holds the command, the choice of the backup, the
order of the phases and also `PhaseB` and `check_fstab` (B1–B5, the exchange of the live `home`).

## Decision Outcome

Deferred by the user: the move touches the most dangerous steps of the restore for tidiness only, and no change
planned needs it. Taken up when the condition above is met.

## Prior art

From the inventory of M17 (2026-11-29).

- Why: supporting; how: own (needs its own).
- The layout of the code.
