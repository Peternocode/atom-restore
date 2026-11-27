---
id: ADR-0053
type: experiment
status: proposed
decision-makers: []
tags: [spec, experiment, deferred]
revisit-when: the first decision found to rest on an unverified fact
---

# ADR-0053: Experiment H10, a mark for assumed facts and a report of them (deferred)

## Hypothesis

A mark `[assumed: ADR-n]` on a fact that is not verified, and a report that lists them, make the agent build less on assumptions.

## Change

The marks of 00-core extended, and `tools/decisions.py report` lists them.

## Metric

Decisions found to rest on an unverified fact.

## Baseline

Baseline (2026-11-27, `tools/nav.py report`, the 7 sessions since the spec was split into `spec/`, this one still running): two such facts known (ADR-0019, ADR-0039).

## More Information

ADR-0044, 10.6.
