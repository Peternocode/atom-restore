---
id: ADR-0052
type: experiment
status: proposed
decision-makers: []
tags: [spec, experiment, deferred]
revisit-when: the first change of a section read by a test together with its code without a decision of the user
---

# ADR-0052: Experiment H9, a commit that changes a section read by a test needs an accepted record (deferred)

## Hypothesis

Refusing a commit that changes a section of the spec which a test reads (the column "Read by a test" of the index) without a `Decision:` of an accepted record prevents the agent from changing the expected values and the code together, at a cost in friction the user accepts.

## Change

The commit-msg hook refuses instead of warning, for those sections only.

## Metric

Such refusals and their causes; silent joint changes found otherwise.

## Baseline

Baseline (2026-11-27, `tools/nav.py report`, the 7 sessions since the spec was split into `spec/`, this one still running): the hook only warns; no silent joint change known.

## More Information

ADR-0044, 10.6.
