---
id: ADR-0074
type: decision
status: accepted
decision-makers: [user]
tags: [scope, meta, architecture]
amended_by: [ADR-0075]
---

# ADR-0074: The two axes of the inventory, and the architecture in it

## Context and Problem Statement

The first draft of M17 step 1 gave each module one source (core, dependency, prior art, own). It labelled `compare`
and `capture` as core and so hid the own parts inside them, and it put `send` (core) and `snapshot` (dependency)
apart although both serve D9 through btrbk: one column mixed two questions, whether a thing is the project's value
and where its code comes from. The user also noted (2026-11-29) that the inventory spoke of code only, while the
architecture has the same axes.

## Decision Outcome

Accepted by the user ("да", 2026-11-29) as the assistant proposed it:

- Two axes, never empty: **why** (core, supporting, generic, after the subdomains of strategic DDD) and **how**,
  per part (dependency, prior art, own, after the axis of evolution of Wardley maps). The sign of a part to look at
  again: supporting or generic made as own.
- The rules of the inventory have their prior art too, checked by a search before they are final (step 0 of
  `spec/changes/m17-inventory-of-prior-art/tasks.md`).
- The architectural decisions (the D of 1.2 and the records of type `decision`) are a step of the inventory by the
  same axes.
- The search: `WebSearch` in its standard mode first, `web-fetch` only for a quotation, `deep-research` at most once.

Whether every architectural record gets the section `## Prior art` of ADR-0067 is left to the user, in that step.

### Confirmation

Pending: M17 (10.9).

## Prior art

- Strategic DDD: core, supporting and generic subdomains; build the core, take the generic. Taken: the axis why.
- Wardley maps: the axis of evolution (genesis, custom-built, product, commodity), apart from the value. Taken: that
  where a thing comes from is an axis of its own.
- Both to be checked again with the other models of step 0 before the rules are final.

## More Information

ADR-0067, ADR-0073, 10.9.
