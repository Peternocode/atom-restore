---
id: ADR-0002
type: decision
status: proposed
decision-makers: []
tags: [meta, spec]
amends: ADR-0001
revisit-when: the user reads the list below, or a detail gets in the way of a record
---

# ADR-0002: How the log is kept: the details chosen while building it

## Context and Problem Statement

ADR-0001 is the form the user agreed (10.2, item A). Building it needed choices the item does not make; they are the
assistant's and are kept apart here so that ADR-0001 holds only what the user decided.

## Decision Outcome

- **The warning is a `commit-msg` hook** (`tools/hooks/commit-msg`, set up with the pre-commit hook), not a failing
  test: a test runs before the message exists, and a test over the whole history would flag every commit before
  the log. It warns and never refuses. A line counts as a decision when it is a row of D or Q, a row of a step 0 of
  a milestone (`| 12 | … |`), or a sentence with "decided" (`tools/decisions.py`, `DECISION_LINE`).
- **A Confirmation without a test** starts with `Pending:` (a named step writes it) or `No check:` (and why). It is
  the one section that may change after acceptance: how a decision is checked can change while the decision stays.
- **Deferred** is not a status: a deferred item is `proposed` with the tag `deferred` and its `revisit-when`, since
  nothing has been decided about it yet. A rejected option is a record of its own with `status: rejected`.
- **`decision-makers` of a `proposed` record is empty**: nobody has decided; the rule of CLAUDE.md says who wrote it.
- **The report** is `tools/decisions.py report`, which also holds the reader the guard uses, so the two cannot
  read a record differently. Standard library only, like the guard.

## Prior art

From the inventory of M17 (2026-11-29).

- Why: generic; how: prior art.
- MADR, the ADR tools compared on 2026-11-26 (named in this record).

## More Information

ADR-0001; 10.2.
