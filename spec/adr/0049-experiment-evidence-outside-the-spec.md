---
id: ADR-0049
type: experiment
status: proposed
decision-makers: []
tags: [spec, experiment, deferred]
revisit-when: H2 has run 20 sessions; or a note of host results gets in the way
---

# ADR-0049: Experiment H4, the evidence outside the spec (deferred)

## Hypothesis

Results of runs and observations on the host kept outside `spec/` (`evidence/`, one file per milestone) do not make them harder to find when they are needed, and make the spec shorter.

## Change

Move the results of E.18, E.20 and the like to `evidence/`.

## Metric

Times the evidence was searched for and not found; size of the notes.

## Baseline

Baseline (2026-11-27, `tools/nav.py report`, the 7 sessions since the spec was split into `spec/`, this one still running): not measured.

## More Information

ADR-0044, 10.6.
