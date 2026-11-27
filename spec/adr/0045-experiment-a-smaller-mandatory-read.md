---
id: ADR-0045
type: experiment
status: accepted
decision-makers: [user]
tags: [spec, experiment]
revisit-when: 20 sessions after the change, or the first mistake traced to the mandatory read
---

# ADR-0045: Experiment H1, a smaller mandatory read

## Hypothesis

A smaller mandatory read at the start of a session (the files CLAUDE.md names) leads to fewer corrections by the user, because the context holds less that does not bear on the task (context rot).

## Change

A budget of the mandatory read, checked by a test; reached with H2.

## Metric

Characters of spec text read before the first change of a session (`before change` of `tools/nav.py`); the corrections of the user per session, counted when a session is reviewed.

## Baseline

Baseline (2026-11-27, `tools/nav.py report`, the 7 sessions since the spec was split into `spec/`, this one still running): the mandatory read is 79 KB (README 6, 00-core 17, 10-plan 56); read before the first change: 134 200, 124 772, 101 537, 60 390 characters in the sessions that began by reading (3 others began with a change).

## More Information

ADR-0044, 10.6.
