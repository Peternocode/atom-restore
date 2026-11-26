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

Pending: step 5 of M10 (10.2) writes the test.
