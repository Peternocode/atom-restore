---
id: ADR-0024
type: decision
status: accepted
decision-makers: [user]
tags: [development]
---

# ADR-0024: The virtual environment is declared in pyproject.toml

## Context and Problem Statement

The tools of the virtual environment were named in comments at the top of `tools/lint.sh` and `tools/measure.py`.

## Decision Outcome

They are declared in `pyproject.toml` as `[dependency-groups]` (PEP 735); the scripts point there.

### Confirmation

No check: `pip install --group dev` from it makes the environment; `tools/lint.sh` and `tools/measure.py` point
there.

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: generic; how: dependency.
- `pyproject.toml` (PEP 621).
