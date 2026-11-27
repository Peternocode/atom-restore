---
id: ADR-0048
type: experiment
status: accepted
decision-makers: [user]
tags: [spec, experiment]
amended_by: [ADR-0058]
revisit-when: the end of M13
---

# ADR-0048: Experiment H3, M13 as one folder of a change

## Hypothesis

A milestone kept as one folder of a change (its steps, its delta to the spec, archived when done; as OpenSpec does) is found and followed with fewer steps than rows of `10-plan`, and its delta merges into the spec without leaving history behind.

## Change

M13 is kept in such a folder as the pilot; the other milestones stay as they are.

## Metric

The reads before the first change of a session on M13; whether, after M13, its delta was merged and the folder archived with nothing of it left in the spec.

## Baseline

Baseline (2026-11-27, `tools/nav.py report`, the 7 sessions since the spec was split into `spec/`, this one still running): no milestone in a folder yet; the reads of the sessions of M11 as above.

## More Information

ADR-0044, 10.6.
