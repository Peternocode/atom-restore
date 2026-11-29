---
id: ADR-0023
type: decision
status: accepted
decision-makers: [user]
tags: [development, meta]
---

# ADR-0023: A map of the layers of checking in E.15

## Context and Problem Statement

The project checks itself in layers (the unit tests, the spec tests, the architecture test, the lint, coverage,
mutation, fuzzing, the VM tests, the drill), each with holes of its own. Nothing said which class of defect each one
catches, so a gap between them shows only after a defect passes all of them (the Swiss cheese model).

## Decision Outcome

E.15 gets a table: the layer, the class of defects it catches, its known holes.

### Confirmation

No check: a description. The lists it rests on are checked by ADR-0011, ADR-0021 and ADR-0022.

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: supporting; how: prior art.
- The Swiss cheese model of layered defences (to check).
