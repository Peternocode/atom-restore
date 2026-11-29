---
id: ADR-0041
type: decision
status: accepted
decision-makers: [user]
tags: [testing, scope]
---

# ADR-0041: One supervised real restore of the working machine

## Context and Problem Statement

Level 3 (9.1) allowed only what changes nothing on the host: a real `restore system` was never run on the working
machine, and the drill of M6 stopped at the dry run. Every step passed in the VM, which has neither the hardware
(NVIDIA, Secure Boot, dual boot) nor, since M8, the network. The user wants to run the restore for real
(2026-11-26): "я хочу сам прогнать сценарий восстановления этой системы на рабочем диске … удалю разделы этой
системы, сделаю установку bazzite и попробую воспользоваться программой с диска бэкапа", with a full image of the
disk first; and to put the fixes this needs into the same milestone ("лучше 1-4 совместить с общим M по реальному
тесту").

## Considered Options

1. Keep 9.1: the VM and the dry run only.
2. One supervised real restore after a full image of the disk, as a milestone with the fixes it needs (chosen).

## Decision Outcome

Option 2, M12 (10.4). The exception is one run, by the user, after the image is taken and read back; 9.1 keeps the
rule for everything else.

### Confirmation

No check: a run by a person. Its result is written in 10 (M12) and E.20.

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: supporting; how: prior art.
- The restore drill: a backup is known only once restored (to check).

## More Information

9.1, 10.4; ADR-0037 (the flagships), ADR-0019 (the digest of a staged deployment, which the run may show).
