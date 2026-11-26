---
id: ADR-0026
type: decision
status: rejected
decision-makers: [user]
tags: [development, vm]
---

# ADR-0026: Compressed base images of the VMs

## Context and Problem Statement

To take less space and fewer writes for the base images (ADR-0010).

## Decision Outcome

Rejected: the guest disks are LUKS, and encrypted data does not compress (measured 2026-11-26: 9667 MB became 9641
MB).
