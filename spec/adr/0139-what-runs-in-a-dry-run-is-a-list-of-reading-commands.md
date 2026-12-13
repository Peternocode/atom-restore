---
id: ADR-0139
type: decision
status: accepted
decision-makers: [user]
tags: [safety, testing, cli]
revisit-when: a dry run changes something, or the list of reading commands grows with a command that can change
---

# ADR-0139: What runs in a dry run is a list of reading commands

## Context and Problem Statement

A command without `mutating=True` runs in a dry run too (E.4). The check knew eight commands that must carry the flag,
so a new `cp` or `chown` without it went unseen (the architecture pass of 2026-12-13, rule 1).

## Considered Options

1. Add more commands to the list of those that change.
2. Turn the list round: name what may run without the flag (chosen by the assistant).

## Decision Outcome

Option 2. `reading_commands` of `spec/data/policies.json` names the commands that only read; a `$` allows no
further argument. A call whose argv is computed is named one by one in `computed_commands` with why. A test fails on
any other call without `mutating=True`.

### Consequences

- Good: forgetting the flag is a failing test, not a dry run that changes the system.
- Bad: a new reading command needs a line in the list; a computed argv is trusted by its reason.

### Confirmation

`tests/test_architecture.py::DryRun` (a call that runs in a dry run only reads).

## What it assumes of the system

That the listed commands change nothing: by their manuals, **not checked** one by one on a recorded system.

## Prior art

Searched 2026-12-13. Ansible's check mode asks each module to say whether it supports a run without changes; the
principle of least privilege names what is allowed, not what is forbidden. Taken: an allow-list. Nothing was found for
a test that reads the calls; the form is that of the project's own tables (ADR-0084).
