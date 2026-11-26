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
