---
id: ADR-0106
type: decision
status: accepted
decision-makers: [user]
tags: [restore, data-safety]
amends: []
---

# ADR-0106: The way back of a restore: four rules

## Context and Problem Statement

The stock rollback fails in classes of its own (ADR-0104), and its defects are not worked around (ADR-0105). What the
restore itself guarantees (ADR-0066) was to be said.

## Considered Options

1. The stock automatic rollback as the guarantee.
2. Four rules that do not depend on it (chosen).

## Decision Outcome

Option 2, proposed by the assistant and accepted by the user ("да", 2026-12-05):

1. The previous version of the system stays intact and in the boot menu, where the person can choose it.
2. Nothing replaced is deleted; how to put it back is written beforehand and works from the previous version.
3. The outcome is checked, not the mechanism: after the restart the program says which deployment booted, whether the
   checks passed and whether that was expected.
4. What is not protected is said: a system that passes the checks and cannot be used is the person's to judge.

The stock rollback stays on as it is; nothing rests on it.

### Consequences

- Good: holds when the automatic way back fails or never starts.
- Bad: in those cases the person acts by hand.

### Confirmation

The VM test of the restore (`vmtests/test_restore.py`): the copy taken in the boot menu and the printed lines followed.

## Prior art

- Why: core; how: prior art.
- The models of the four rules, found after they were proposed: ADR-0104, its prior art (Android A/B, snapper, NixOS).

## More Information

ADR-0066, ADR-0104, ADR-0105.
