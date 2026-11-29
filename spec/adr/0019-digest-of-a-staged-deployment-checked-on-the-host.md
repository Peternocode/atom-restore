---
id: ADR-0019
type: decision
status: accepted
decision-makers: [user]
tags: [program, ostree]
---

# ADR-0019: The digest of a staged deployment is checked on the host

## Context and Problem Statement

A3 compares the digest of the staged deployment with the one the backup recorded (E.21). That `rpm-ostree status
--json` shows a digest for a staged deployment has not been seen on a real staged rebase.

## Decision Outcome

The user checks it on the host when an update is staged, and the result is written into E.21.

### Confirmation

Pending: the user, when the host stages an update.

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: supporting; how: own (needs its own).
- A fact of rpm-ostree to observe.
