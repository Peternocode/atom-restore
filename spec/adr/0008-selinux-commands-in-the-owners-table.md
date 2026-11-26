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

Pending: step 4 of M10 (10.2) writes the test.
