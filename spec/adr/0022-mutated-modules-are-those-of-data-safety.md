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

Pending: step 5 of M10 (10.2) writes the test.
