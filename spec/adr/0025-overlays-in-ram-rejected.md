---
id: ADR-0025
type: decision
status: rejected
decision-makers: [user]
tags: [development, vm]
---

# ADR-0025: Overlays of the VM disks in RAM

## Context and Problem Statement

To keep the writes of a VM run off the SSD (ADR-0010).

## Decision Outcome

Rejected: the machine has 14 GB of RAM and a run needs about 19 GB of overlays.
