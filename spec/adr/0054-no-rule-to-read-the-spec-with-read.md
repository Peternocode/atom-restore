---
id: ADR-0054
type: decision
status: accepted
decision-makers: [user]
tags: [spec, meta]
amends: ADR-0044
---

# ADR-0054: No rule that the agent reads the spec with the Read tool

## Context and Problem Statement

ADR-0044 took "the reads made visible: the agent reads the spec with the Read tool (a line in CLAUDE.md)". The user
asked why it was promised. `tools/nav.py` already recognises reads by `cat`, `sed -n` and `grep` (all 483 reads of the
baseline were of that kind), so only a hook that matches the Read tool alone would need the rule, and that is H7
(ADR-0051), deferred. The rule would also cost a call more per section (grep for the line, then Read with an offset)
and would make "reads by Read" a measure of obedience to the rule, not of the work.

## Decision Outcome

The point is withdrawn ("убрать шаг 4 из 10.6 и строку о Read из ADR-0044"); the step left 10.6. If H7 is ever run,
its hook sees the reads of Bash as well as of Read (ADR-0051).

### Confirmation

No check: a rule not made.

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: supporting; how: own (needs its own).
- This spec.

## More Information

ADR-0044, ADR-0051, 10.6.
