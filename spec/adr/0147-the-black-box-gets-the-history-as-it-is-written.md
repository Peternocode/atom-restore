---
id: ADR-0147
type: decision
status: accepted
decision-makers: [user]
tags: [history, blackbox]
revisit-when: the black box lacks what was run before a failure
---

# ADR-0147: the black box gets the history as it is written

## Context and Problem Statement

With ADR-0146 the black box got the history only during a restore. On 2026-12-14 the user, finding the volume empty
after a `send`: the black box should get data when it appears, that is its point.

## Decision Outcome

Decided by the user on 2026-12-14 ("да" to the explained behaviour). Spec 5.6, "The black box gets each entry at
once". This widens ADR-0117: the volume holds the history of commands, not only of restores.

### Consequences

- Good: what led to a failure is off the system disk before it happens.
- Bad: the arguments and errors of commands are on an unencrypted volume all the time; `config set` says so.
- Bad: each changing command mounts and writes the volume twice.

### Confirmation

`tests/test_history.py::BlackBoxTests`; `vmtests/test_black_box.py`.

## What it assumes of the system

As ADR-0126 and ADR-0146. That an entry sent with `logger` is read back after `journalctl --sync` was not checked on
a recorded system.

## Prior art

The log shipping of ADR-0146. Not searched further: it moves the time of an existing copy.
