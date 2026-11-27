---
id: ADR-0047
type: experiment
status: accepted
decision-makers: [user]
tags: [spec, experiment]
revisit-when: 20 sessions after the change
---

# ADR-0047: Experiment H6, each module names its note, with a test

## Hypothesis

When the docstring of every module names the note of the spec that describes it, and a test holds that, the agent reads the note before it changes the module more often.

## Change

A test over the table of notes of `spec/README.md`: the docstring of each module named there names its note (`E.n`).

## Metric

The share of modules changed in a session before their note was read (`without note` of `tools/nav.py`).

## Baseline

Baseline (2026-11-27, `tools/nav.py report`, the 7 sessions since the spec was split into `spec/`, this one still running): 26 of 83 changed modules (31 %) were changed before their note was read; in this session 7 of 10.

## More Information

ADR-0044, 10.6.
