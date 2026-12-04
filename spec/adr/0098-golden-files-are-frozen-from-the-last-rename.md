---
id: ADR-0098
type: decision
status: proposed
decision-makers: []
tags: [development, disk-format]
amends: [ADR-0034]
revisit-when: the user reads it, or the program is renamed again
---

# ADR-0098: The golden files are frozen from the last rename of the program

## Context and Problem Statement

E.10 records the golden files again at a rename; the test of ADR-0034 refused any change in the whole history.

## Decision Outcome

The test counts history after the last commit that changed the line `NAME = ...`. While that commit is being made
(`NAME` differs from `HEAD`) it checks nothing. Weak side: any change of that line moves the baseline.

## Prior art

Searched 2026-12-04 for an exception of a rename to a rule of frozen golden files: nothing found.
