---
id: ADR-0013
type: decision
status: accepted
decision-makers: [user]
tags: [development, zones]
---

# ADR-0013: Development takes the best tool for the task, in the virtual environment

## Context and Problem Statement

"Standard library only" is a constraint of the delivered program (2.1, 8, D8): it runs from the backup disk on a
fresh system with no network and nothing layered on the image. E.15 had carried it over to the tests ("Not
Hypothesis: it would be a dependency of the tests themselves"), a choice of the assistant standing as a decision.
The user (2026-11-26): "I have nothing against dependencies myself."

## Decision Outcome

For development, testing and measuring, the best tool for the task, installed in the virtual environment
(`~/.venvs/smartsnap-dev`); not taking one needs a reason other than that it is a dependency (unavailable for the
Python of the machine, cost, flakiness), and the reason is written. The baseline unit tests and the hook still run
without the environment. The mention of `mypy`, which neither the environment nor `lint.sh` has, is removed from
E.15.

### Confirmation

No check: a rule for choosing tools. The baseline that stays is held by the hook, which runs the unit tests without
the environment (`tools/hooks/pre-commit`).

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: supporting; how: own (needs its own).
- The rule of a zone (4.3).
