---
id: ADR-0008
type: decision
status: accepted
decision-makers: [user]
tags: [program]
---

# ADR-0008: restorecon, chcon and selinuxenabled are in the table of owners

## Context and Problem Statement

The table of owners of E.10 keeps each external command that a top quality attribute depends on in named modules.
The labels of restored files (7.5, 7.6) are such a dependency, and their commands were in no row.

## Decision Outcome

`restorecon`, `chcon` and `selinuxenabled` get rows in the table, with the modules that build them today as owners.

### Confirmation

`tests/test_architecture.py`, which reads the table of owners of E.10 and fails on a command built outside its
owners.

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: supporting; how: own (searched).
- As for the owners of E.10.
