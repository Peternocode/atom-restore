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

Pending: step 5 of M10 (10.2) writes the test.
