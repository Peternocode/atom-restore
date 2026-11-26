---
id: ADR-0017
type: decision
status: accepted
decision-makers: [user]
tags: [development]
---

# ADR-0017: Mutation and fuzzing runs before a milestone is closed

## Context and Problem Statement

`tools/measure.py mutants` and `fuzz` are report-only (E.15) and were run when someone remembered. A mutation run
over the whole list takes hours; over the functions a milestone changed it takes minutes (the diff-based practice).

## Decision Outcome

Before a milestone is closed: `tools/measure.py mutants` over the functions it changed, and `tools/measure.py fuzz`
with a new seed; the results go into E.15.

### Confirmation

No check: a step of closing a milestone, done by hand; its result is written in E.15.
