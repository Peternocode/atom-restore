---
id: ADR-0044
type: decision
status: accepted
decision-makers: [user]
tags: [spec, meta]
amends: ADR-0001
amended_by: ADR-0054
---

# ADR-0044: The spec for an agent: defects fixed, two rules, the rest as experiments

## Context and Problem Statement

A review of the spec with the user (2026-11-26/27) against the practices of agent-friendly specifications found
defects, two rules the user holds, and many proposals whose effect on the agent's work is not known. The user: "часть
плана это точно гипотезы, которые так и надо оформить и после исполнения проверить их влияние на работу, когда
накопится история", then "да, записывай и начинай с nav.py".

## Considered Options

1. The whole restructuring at once.
2. A minimal cleanup only.
3. Defects and rules now, cheap experiments measured against a baseline, the rest deferred to data (chosen).

## Decision Outcome

Option 3, M14 (10.6):

- **Defects, fixed:** E.16 patched instead of rewritten (its step 5 names `btrbk-send.conf` and the text an hourly
  snapshot, neither exists since D9); 7.5 promises a `flatpak update` the code does not run; the never-transferred
  groups of 7.6 written twice (the table and `restore_etc.NEVER_GROUPS`) with no test; the note of the coming
  replacement in D3.
- **Two rules** in the rules for editing of `spec/README.md`: the spec is the current state and the plan, a record
  of the log is why (as ADR-0001 says); a change rewrites the text, no patches and no "since X".
- **Hypotheses are experiments**: a record of the new type `experiment` (this amends the types of ADR-0001), with
  the hypothesis, the change, the metric, the baseline and when to revisit. Running: ADR-0045 (H1), ADR-0046 (H2),
  ADR-0047 (H6), ADR-0048 (H3, M13 as its pilot). Deferred until data: ADR-0049 to ADR-0053 (H4, H5, H7, H9, H10).
- **The reads made visible**: the agent reads the spec with the Read tool (a line in CLAUDE.md), so that a hook and
  `tools/nav.py` see every read (it was H8; it is a means of measuring, not a claim about quality).
- **The baseline first**, with `tools/nav.py`, before any change.

A small history (one user, about ten sessions a month) shows clear failures and tendencies, not proof; the most
useful evidence is the reading before a concrete mistake.

### Confirmation

`tests/test_nav.py`, `tests/test_decisions.py`.

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: supporting; how: own (needs its own).
- This spec.

## More Information

10.6; ADR-0001, ADR-0002; the review of 2026-11-27 (practices: OpenSpec, Spec Kit, Kiro, Agent Skills, llms.txt,
context rot, agentic search).
