---
id: ADR-0051
type: experiment
status: proposed
decision-makers: []
tags: [spec, experiment, deferred]
revisit-when: the result of H6 after 20 sessions
---

# ADR-0051: Experiment H7, a hook that reminds of the note of a module (deferred)

## Hypothesis

A hook that, when a module is changed and its note was not read in the session, prints where the note is, helps more than it disturbs.

## Change

A PreToolUse hook on Edit and Write of `src/smartsnap/*.py`, using the table of notes and the transcript of the session; it counts the reads of Bash (`cat`, `sed -n`, `grep`) as well as of Read, as `tools/nav.py` does, since no rule makes the agent read with Read (ADR-0054).

## Metric

As H6, and the user's judgement of the noise.

## Baseline

As H6 (ADR-0047).

## More Information

ADR-0044, 10.6.
