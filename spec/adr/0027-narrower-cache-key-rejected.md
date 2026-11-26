---
id: ADR-0027
type: decision
status: rejected
decision-makers: [user]
tags: [development, vm]
---

# ADR-0027: A narrower key of the cache of the prepared source

## Context and Problem Statement

The prepared source of the VM tests is cached (E.20) under a key that changes with the build; a narrower key would
rebuild it less often.

## Decision Outcome

Rejected: a stale source would hide a fault of `send`, which is what prepares it.
