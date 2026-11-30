---
id: ADR-0010
type: decision
status: accepted
decision-makers: [user]
tags: [development, vm]
amended_by: [ADR-0090]
---

# ADR-0010: Only test_restore copies lib/flatpak in a VM run

## Context and Problem Statement

A full VM run wrote about 49–57 GB to the host's SSD (E.20), and four scenarios copied `/var/lib/flatpak` (7.2 GB)
of the source for real. The reason in E.20 was that the fresh system with them is the realistic case. The user asked
whether everything was done to keep large writes off the SSD.

## Considered Options

1. Keep the four copies.
2. Overlays in RAM, compressed base images, a narrower key of the cache (ADR-0025 to ADR-0027, rejected).
3. Copy it in one scenario and let the others keep it (chosen).

## Decision Outcome

Only `test_restore` copies `lib/flatpak` for real: it is the scenario that checks the copy of B7. `test_continue`
and `test_other_machine` keep it with `--var-keep`; `test_resume` interrupts the copy of a directory of its own
(about 0.5 GB, `--var-take`). About 20 GB less per run. This replaces the reason of E.20 for these three.

### Confirmation

`vmtests/test_continue.py`, `vmtests/test_other_machine.py` and `vmtests/test_resume.py` keep it, and
`vmtests/test_restore.py` copies it; how much less a run writes is shown by `tools/vm.py writes` (E.20).

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: supporting; how: own (needs its own).
- The writes of the VM tests (E.15).
