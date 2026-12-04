---
id: ADR-0003
type: decision
status: accepted
decision-makers: [user]
tags: [program, disk-format]
---

# ADR-0003: The disk prefix bazzite_ is defined once, in parsers

## Context and Problem Statement

The prefix of the directories on the backup disk (`bazzite_home`, 4.2) was defined in `render` and written again as
a literal in `snapshots`, which belongs to the portable part (D8) and may not import `render` (E.10). Found by grep
in the architecture review of 2026-11-26: a change of one copy leaves `list` and `restore path` reading the wrong
directory.

## Decision Outcome

The prefix is a constant of `parsers`, beside `SAVEPOINT_SUFFIX`, which `render` already takes from there; `render`
and `snapshots` import it, and a test fails on the literal anywhere else.

### Confirmation

`tests/test_architecture.py::Policies.test_each_policy_is_kept_outside_its_owners_and_exceptions` fails on the literal anywhere but `parsers`.

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: supporting; how: prior art.
- One fact in one place (the spec's rule 1, DRY).
