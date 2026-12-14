---
id: ADR-0150
type: decision
status: proposed
decision-makers: []
tags: [blackbox, restore]
revisit-when: a pause is still seen after a step of a restore with a black box
---

# ADR-0150: A big file that the black box has is not copied again

## Context and Problem Statement

The black box copied every file of the restore's directory after each recorded step. In the restore of the working
machine (2026-12-14) the two difference files were 278 MB and 292 MB, on a FAT stick: steps with nothing to do took
40 to 64 s each, with nothing on the screen.

## Considered Options

1. Copy everything, and show that it is copying.
2. Leave a big file alone when the box has it with the same size and time of change (chosen).
3. Compare the content.
4. Do not put the difference files in the box.

## Decision Outcome

A file of 1 MiB or more is not written when the copy has its time of change, less than 2 s apart (the size too, until ADR-0155 packed the copy); after
a write the copy gets the time of the source. A smaller file is written each time. A copy that takes longer than a
second says so (ADR-0115).

### Consequences

- Good: the difference files are written to the box once for a run.
- Bad: that once still takes as long as the stick needs; the files are not made smaller.

### Confirmation

`tests/test_blackbox.py::CopyTests`. Not run in the VM or on a stick.

## What it assumes of the system

That FAT keeps a time of change to 2 s and that `os.utime` sets it: not checked on a recorded system. A time shifted
by a change of the time zone makes one more copy, nothing worse.

## Prior art

Searched 2026-12-14: rsync's quick check (size and time of change) and `--modify-window` for FAT, whose times have a
2 s resolution (rsync man page; lists.samba.org bug 12915). Taken: both. Not taken: `--checksum`, which reads the
copy back from the slow volume.
