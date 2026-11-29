---
id: ADR-0014
type: decision
status: accepted
decision-makers: [user]
tags: [development]
---

# ADR-0014: Property-based tests with Hypothesis in tests/prop

## Context and Problem Statement

The fuzzer of E.15 breaks real output in known ways and has no feedback from coverage; the restore is checked step by
step but not after an interruption at every step. Hypothesis (6.170 for the Python of the machine) generates
structured inputs and stateful sequences and shrinks a failure to its smallest case.

## Decision Outcome

Hypothesis in the virtual environment; tests in `tests/prop/`, which the hook skips without it: a stateful test that
interrupts `restore system` on the doubles after any step and checks that a rerun reaches the same state and
removes nothing (D7, 7.2); round trips (the marker, snapshot names, edits of `config.toml`); structured inputs for
the readers of JSON and tar.

### Confirmation

`tests/prop/test_restore_rerun.py::RerunAfterACrash` and `tests/prop/test_formats.py::RoundTrips`,
`tests/prop/test_formats.py::StructuredInputs`; the hook runs them when Hypothesis is installed.

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: generic; how: dependency.
- Hypothesis.
