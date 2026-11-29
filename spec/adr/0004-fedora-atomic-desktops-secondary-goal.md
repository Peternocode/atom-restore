---
id: ADR-0004
type: decision
status: accepted
decision-makers: [user]
tags: [scope]
---

# ADR-0004: The Fedora Atomic Desktops are a secondary goal; 2.3 is unchanged

## Context and Problem Statement

The user stated the goal in step 0 of the architecture review of 2026-11-26: a wrapper of btrbk for Bazzite first
and for the other Fedora Atomic Desktops second. The spec named only Bazzite (2.1 had no such line; 2.3 checks a
supported configuration). Q26 decided how a system booted from an ostree branch is treated.

## Decision Outcome

2.1 states the Fedora Atomic Desktops as a secondary goal, an intention: it shapes choices (ask the target, E.10;
the owners of the ostree backend, E.10) and says where the work of supporting them goes (Q26 (b)), but supports
nothing by itself. 2.3 does not change; support of another image is decided apart, on signals of use (M9).

### Confirmation

No check: an intention of scope. What does not change is held by the checks of 2.3 (`tests/test_preflight.py`).

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: core; how: own (needs its own).
- The scope.
