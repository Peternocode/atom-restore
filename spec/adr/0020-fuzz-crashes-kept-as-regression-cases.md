---
id: ADR-0020
type: decision
status: accepted
decision-makers: [user]
tags: [development, disk-format]
---

# ADR-0020: Inputs that crashed a reader are kept as regression cases

## Context and Problem Statement

A crash found by the fuzzer was fixed and its input lost: the random seed reproduces it only with the same code.

## Decision Outcome

Each input that crashed a reader is kept as a case next to the golden files and read by the tests on every run.

### Confirmation

The kept cases run with the rows of their module (`tests/fuzz.py`, `regression_cases`), in
`tests/test_restore_etc.py::FuzzTests` and `tests/test_parsers.py::FuzzTests`.

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: generic; how: prior art.
- The regression corpus of libFuzzer and OSS-Fuzz, Hypothesis's example database (to check).
