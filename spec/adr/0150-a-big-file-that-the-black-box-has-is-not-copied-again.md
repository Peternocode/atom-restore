---
id: ADR-0150
type: decision
status: accepted
decision-makers: [user]
tags: [blackbox, restore]
revisit-when: a pause is still seen after a step of a restore with a black box
---

# ADR-0150: A file that the black box has is not copied again

## Context and Problem Statement

The black box copied every file of the restore's directory after each recorded step. In the restore of the working
machine (2026-12-14) the two difference files were 278 MB and 292 MB, on a FAT stick: steps with nothing to do took
40 to 64 s each, with nothing on the screen.

## Considered Options

1. Copy everything, and show that it is copying.
2. Leave a file of 1 MiB or more alone when its copy has the same time of change, 2 s apart at most (rsync's quick
   check; in the program for a day).
3. Compare with the size, time and inode of the source, recorded beside the copy (git's index).
4. Compare the content with the copy.
5. Compare the sha256 of the source with the one recorded beside the copy (chosen).

## Decision Outcome

Beside the copies, `copied.json` holds the sha256 of the source each was made from. A file of any size is written when
its sha256 differs, when the copy is missing or when the record cannot be read. A copy that takes longer than a second
says so (ADR-0115). 1 MiB is only where packing starts (ADR-0155).

### Consequences

- Good: one rule; nothing is assumed of the times of FAT or of how a file is changed; the stick is not read but for
  the record.
- Bad: every file of the run is read and hashed after each step (sha256 of 570 MiB in memory took 0.31 s on the
  working machine; the read from its disk was not measured). A damaged copy is not noticed.

### Confirmation

`tests/test_blackbox.py::CopyTests`, `vmtests/test_black_box.py`. Not run on a stick.

## What it assumes of the system

Nothing of the volume beyond what a copy needs: not its times and not its inodes. Nobody else writes into the folder
of a run; a copy changed there by hand stays as it is while its source does not change. Not checked.

## Prior art

Searched 2026-12-14. SCons records the content signature of each source (`.sconsign`) and compares with it: taken.
Its `MD5-timestamp`, which hashes only after a change of time and may miss a change within a second: not taken. restic
and borg decide by time, size and inode, so as not to read much data, and git's index by `stat` with the content in
doubt (racy git): not taken, the files here are few and cheap to read. rsync's quick check (option 2): not taken.
In the program itself the capture bundle already does this (`capture.write_bundle`: a file whose sha256 is the one
in the manifest is linked, not written). No tool was found that keeps this record on a slow destination; one search, not a proof that there is none.
