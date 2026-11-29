---
id: ADR-0022
type: decision
status: accepted
decision-makers: [user]
tags: [development]
---

# ADR-0022: The mutated modules are the modules of data safety

## Context and Problem Statement

The modules of `[tool.mutmut]` in `pyproject.toml` and the list of E.15 (the owners of E.10) are two copies.

## Decision Outcome

A test fails when they differ.

### Confirmation

`tests/test_measure.py::MutatedModules`.

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: supporting; how: own (needs its own).
- Which modules guard the data.
