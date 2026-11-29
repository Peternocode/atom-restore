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

`tests/test_restore_etc.py::EtcTests.test_without_selinux_nothing_is_relabelled` and
`tests/test_restore_after.py::PhaseCTests.test_c1_without_selinux_relabels_nothing`; the one place is held by the
table of owners (ADR-0008).

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: supporting; how: prior art.
- One fact in one place.
