---
id: ADR-0018
type: decision
status: accepted
decision-makers: [user]
tags: [development, vm]
---

# ADR-0018: The dist directory of the VM harness is defined once

## Context and Problem Statement

`/var/tmp/smartsnap-dist`, where the build is copied in the guest, was written in three places of the harness
(`tools/vm.py`, `vmtests/scenario.py`, `vmtests/populate.sh`).

## Decision Outcome

One constant, imported by the others.

### Confirmation

No check: the constant `vm.GUEST_DIST` is imported by `vmtests/scenario.py`, and `populate.sh` refuses to run
without the `TOOL` that scenario gives it.

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: supporting; how: prior art.
- One fact in one place.
