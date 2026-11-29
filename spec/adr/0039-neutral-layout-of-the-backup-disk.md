---
id: ADR-0039
type: decision
status: accepted
decision-makers: [user]
tags: [disk-format, scope]
revisit-when: step 2 of M11 starts, which carries it out
---

# ADR-0039: The snapshots on the backup disk go under snapshots/<subvolume>, not bazzite_<subvolume>

## Context and Problem Statement

The directories of the snapshots on the disk are `bazzite_home` and `bazzite_var` (4.2), a name taken from the
user's btrbk setup before smartsnap. With other images used since ADR-0037 the name is wrong for them. A prefix that
names the system was weighed and not taken (2026-11-26): the directory is made once by `disk enroll` and lives for
years, while the image changes (a rebase, a reinstall onto another image) and the incremental chain of `home` and
`var` goes on across it; a directory holds snapshots of several images, while `image.json` in each snapshot (E.2)
says the image of that one; and a short name of a system needs a table of systems again.

## Considered Options

1. Keep `bazzite_` as the name of the format, not of the system.
2. A neutral name: `snapshots/home` and `snapshots/var` (chosen), `snap_home`, or `home` at the root of the disk.
3. A prefix by the image of the system.

## Decision Outcome

Option 2, `snapshots/<subvolume>` (user: "пожалуй нейтральный префикс лучше", then the choice of the layout and
"только записать решение"). Carried out together with step 2 of M11, not now. As put to the user and chosen:

- a new format of the disk, 2 (E.2): new disks get the new layout and a marker of format 2;
- `send` moves an old disk itself: it renames the directories on the disk and updates the marker;
- the readers (`list`, `restore path`, `restore system`) read both layouts, so a disk not plugged in for a long
  time stays readable.

Assumption, to be checked when it is built: btrbk finds the parent of an incremental transfer by `received_uuid`
and not by path (3.4), so the next `send` after the rename stays incremental. In the VM, then on the host's disk.

Not part of it: `list` showing the image of each snapshot from its `image.json` (proposed in the same discussion,
not decided).

### Confirmation

Pending: step 2 of M11 writes the golden files of format 2, the test that a format 1 disk is read and moved, and a
VM test of an incremental `send` after the move.

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: supporting; how: own (needs its own).
- A neutral name (ADR-0004).

## More Information

ADR-0003 (the prefix defined once), ADR-0037; 4.2, E.2, 10.3.
