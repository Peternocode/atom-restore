---
id: ADR-0046
type: experiment
status: accepted
decision-makers: [user]
tags: [spec, experiment]
revisit-when: the first review of a mistake after the change, or 20 sessions
---

# ADR-0046: Experiment H2, no chronicles or closed items in the mandatory read

## Hypothesis

Without the chronicles of the milestones, the closed questions and the done steps of M10 in the mandatory read, the agent acts less often on stale text (distractors that are close to the task harm most).

## Change

The rows of the milestones become one line of status with references; the closed Q one line with where the answer is; the done steps of M10 and the chronicles go to a file of their own that the index names with "read when: history".

## Metric

Mistakes whose review shows a stale passage read before them; size of `10-plan`.

## Baseline

Baseline (2026-11-27, `tools/nav.py report`, the 7 sessions since the spec was split into `spec/`, this one still running): `10-plan` 56 KB, of it about 17 KB in the rows of the milestones (M6 alone 3.1 KB), 19 KB in the table of Q with 18 of 30 closed, 81 dates. One stale passage known (E.16, ADR-0044); no mistake traced to it yet.

## More Information

ADR-0044, 10.6.
