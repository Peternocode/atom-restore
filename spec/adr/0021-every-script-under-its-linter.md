---
id: ADR-0021
type: decision
status: accepted
decision-makers: [user]
tags: [development]
---

# ADR-0021: Every shell and Python file is under its linter

## Context and Problem Statement

The gap of ADR-0009 was found by hand; the next new directory would repeat it.

## Decision Outcome

A test fails when a `*.sh` or `*.py` file of the project is not under the linter of its language.

### Confirmation

`tests/test_lint.py::EveryScriptIsLinted`.

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: generic; how: dependency.
- Ruff, shellcheck.
