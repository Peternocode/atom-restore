---
id: ADR-0006
type: decision
status: accepted
decision-makers: [user]
tags: [program]
---

# ADR-0006: One function says whether SELinux is enabled

## Context and Problem Statement

Four places that decide about the labels of restored files each asked on their own whether SELinux is enabled
(architecture review, 2026-11-26). The same question answered in four places can be answered four ways.

## Decision Outcome

One function in `context` answers it; the four places call it.

### Confirmation

Pending: step 4 of M10 (10.2) writes the test.
