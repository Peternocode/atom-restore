---
id: ADR-0145
type: decision
status: accepted
decision-makers: [user]
tags: [blackbox, cli]
revisit-when: a restore runs without the black box that the person thought was there
---

# ADR-0145: `status` and `config set` say what black box is found

## Context and Problem Statement

On 2026-12-14 the user, having switched the black box on, asked how to learn how many there are and where. The program
said only `on`; whether a volume had the label showed only during a restore.

## Decision Outcome

Decided by the user on 2026-12-14 ("да" to the explained lines). `status` and `config set blackbox.volume` print one
line: off; the device with the label and its mount point; none; several, which a restore does not choose among
(ADR-0126); or the folder and whether it is there. Nothing is mounted or written.

### Consequences

- Good: a flash drive with the wrong label is seen before it is needed.
- Bad: it is what is connected now, not at the restore, on another system.

### Confirmation

`tests/test_blackbox.py::StateLineTests`.

## What it assumes of the system

As ADR-0126: `lsblk` lists the label of a volume that is not mounted. Seen on the host on 2026-12-14 with a FAT flash
drive.

## Prior art

Not searched beyond ADR-0126: the line repeats what that record decided the restore says, at another time.
