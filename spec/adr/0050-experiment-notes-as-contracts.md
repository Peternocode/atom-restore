---
id: ADR-0050
type: experiment
status: proposed
decision-makers: []
tags: [spec, experiment, deferred]
revisit-when: the first difference between a note and the code found after the cleanup of M14
---

# ADR-0050: Experiment H5, notes as contracts, not as retellings of the code (deferred)

## Hypothesis

Notes that state the contract and the reason instead of retelling the code drift less from the code.

## Change

Rewrite the notes E.n that retell the code without a test.

## Metric

Differences of a note and the code found by tests or in the work.

## Baseline

Baseline (2026-11-27, `tools/nav.py report`, the 7 sessions since the spec was split into `spec/`, this one still running): one known (E.16).

## More Information

ADR-0044, 10.6.
