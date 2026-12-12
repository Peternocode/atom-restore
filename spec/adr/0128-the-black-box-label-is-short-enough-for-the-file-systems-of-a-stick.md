---
id: ADR-0128
type: decision
status: accepted
decision-makers: [user]
tags: [restore, log, tests]
amends: ADR-0126
revisit-when: a file system of a stick that cuts or refuses the label `atom-box`, or a person who wants another label
---

# ADR-0128: The label of the black box is `atom-box`, short enough for the file systems of a stick, and compared without case

## Context and Problem Statement

ADR-0117 and ADR-0126 name the label `atom-restore-blackbox`: 21 characters. The VM test of the black box
(`vmtests/test_black_box.py`, 2026-12-12) formatted a disk with `mkfs.ext4 -L atom-restore-blackbox` and the restore
said that no volume has the label: ext4 keeps 16 characters and the label read back was `atom-restore-bla`. The
unit tests could not show it, because their doubles list whatever label the test gives (E.20, the row "what the
doubles cannot show"). A flash drive is mostly FAT or exFAT, whose limits are lower still: with that label the
feature would work on almost no stick the person owns.

## Decision Outcome

1. **The label is `atom-box`** (8 characters): it fits ext4 (16), XFS (12), exFAT (15), FAT (11), NTFS (32) and
   btrfs (255). It is the constant `blackbox.LABEL`.
2. **It is compared without regard to case**: FAT keeps a label in capitals (`ATOM-BOX`), and `lsblk` shows it so.
3. **The folder of the runs inside the volume and the mount point stay long and named for the program**
   (`atom-restore-blackbox`, `/run/atom-restore-blackbox`): they have no such limit, and a person who opens the
   stick sees whose folder it is.
4. **Nothing is carried over from the earlier label** (ADR-0124): the label never worked on a real volume.

### Consequences

- A volume of another file system with a label that is cut by its file system at the length of the old name now
  fails in the same way as before, but no stick the person formats by the instruction needs such a name.
- The instruction (`config set` says it, `blackbox.told`) names the new label.

### Confirmation

`tests/test_blackbox.py::OpenTests`: a label in capitals is found. `vmtests/test_black_box.py` formats an ext4 disk
with the label and the restore finds it; it is the test that showed the old label was cut. Its run of 2026-12-12 (515 s)
with the new label passed: `vmtests/test_black_box.py::BlackBoxTest`.

## What it assumes of the system

- That the label limits are those named: ext4 16 seen in the VM (the label read back was cut to 16 characters);
  XFS 12, FAT 11 and exFAT 15 from the tools' own messages and a table in the code of ChromiumOS
  (`cros-disks/filesystem_label.cc`); not checked on a recorded system.
- That `lsblk` reports the label of a FAT volume in capitals: not checked; the comparison does not depend on it.

## Prior art

- Why: supporting; how: prior art.
- **ChromiumOS `cros-disks`** (`filesystem_label.cc`): a table of the longest label of each file system (vfat 11,
  exfat 15, ntfs 32, and others) used to refuse a label before formatting. Taken: the limits. Not taken: the
  checking of a label by the program, since the program never formats.
- **Red Hat note on `xfs_admin -L`**: a label longer than 12 is truncated to 12. The same cut that the VM showed for
  ext4.
- **The label of a rescue stick by other tools** (Ventoy, Fedora Media Writer, `ARCH_…`): short capital labels that
  fit FAT. Taken: short, one word with a hyphen.

## More Information

- Amends ADR-0126 item 1 and the label of ADR-0117 item 1.
