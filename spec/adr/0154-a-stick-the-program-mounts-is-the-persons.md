---
id: ADR-0154
type: decision
status: accepted
decision-makers: [user]
tags: [blackbox]
revisit-when: a person cannot write to the black box, or an ext4 volume is used for it and notes are wanted
---

# ADR-0154: A stick that the program mounts is the person's

## Context and Problem Statement

On 2026-12-14 the person saved a note to the black box stick without root in the first run, where the desktop had
mounted it, and needed root later, where the program had mounted it.

## Considered Options

1. Leave it.
2. `uid=` and `gid=` of the configured user for a file system without owners (chosen).
3. Change the owner of the folders on the volume.

## Decision Outcome

vfat, exfat and ntfs are mounted with `uid=` and `gid=` of the configured user. ext4 and others keep their owners and
are mounted as before: nothing on the volume is changed.

### Consequences

- Good: a note can be saved beside the history.
- Bad: that user can also change the history on the stick; they are the administrator of the machine.

### Confirmation

`tests/test_blackbox.py`. Not run in the VM or on a stick.

## What it assumes of the system

That the user of the configuration is in `/etc/passwd` of the system that runs (on a fresh system, the one made by
the installer), and that the three drivers take `uid=` and `gid=`: not checked on a recorded system.

## Prior art

udisks mounts a removable FAT volume with `uid=` and `gid=` of the caller. Known, not searched again.
