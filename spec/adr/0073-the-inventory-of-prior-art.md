---
id: ADR-0073
type: decision
status: accepted
decision-makers: [user]
tags: [scope, meta]
---

# ADR-0073: The inventory of prior art, a milestone of its own

## Context and Problem Statement

After ADR-0067 the user observed (2026-11-29) that the main decisions of the project are set clearly by them, while
the other levels are partly hidden: code written without a reference reads as a claim that nobody wrote such a thing
before, which is mostly not so. A module without its source is to an architectural decision what "undefined" is to
a value. The user asked for a sorting of the code into what is the project's own value and what is taken or follows
a model, and, in the same step, for the machine-readable parts of the spec (tables that the tests parse).

## Decision Outcome

Decided by the user ("да добавь этот пункт в шаг инвентаризации", 2026-11-29):

- The inventory is a step of its own, M17 (10, 10.9): the source of every module, and the form of every
  machine-readable part of the spec. It only reads and records; rewrites follow as items of the plan.
- The machine-readable parts are an item of it. The user's first view, not final: the data as the source, the view
  for people generated from it.

The values of a source, where it is kept, its test and the order after the inventory are the assistant's proposals,
written in 10.9 to be decided in the step.

### Confirmation

Pending: M17 (10.9).

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: supporting; how: own (needs its own).
- This project.

## More Information

ADR-0015, ADR-0067, ADR-0068, 4.3, E.10, 10.9.
