---
id: ADR-0126
type: decision
status: accepted
decision-makers: [user]
tags: [restore, log, debug, tests]
amends: ADR-0117
amended_by: ADR-0128
revisit-when: the first person who puts the black box on a volume that has a label of another name, or a restore that finds two volumes with the label
---

# ADR-0126: The black box is found by its label or by a path, two volumes are refused, and a VM test covers it

## Context and Problem Statement

ADR-0117 finds the black box volume by the label `atom-restore-blackbox` and nothing else. Two cases it does not
cover came up on 2026-12-12 (the user asked): a volume that is already mounted with a label of another name (a flash
drive that the file manager mounted under `/run/media/…`), and a second volume with the label, which happens as soon
as the person changes the flash drive. And ADR-0117 says a VM test belongs to it, without saying what it covers.

## Decision Outcome

Decided by the user on 2026-12-12 ("да" to the explained points, then to the record); the wording is the assistant's.

1. **`config set blackbox` takes `on` or a path.** `on` finds the volume by its label (ADR-0117, item 1); a path to
   a folder is used as it is, on any mounted filesystem with room and a writeable folder, whatever its label or
   type. The program creates the folder for the runs inside it, and nothing else; it never creates or formats a
   filesystem.
2. **Two volumes with the label are refused, not guessed**: the run says which two (device and mount point where
   there is one) and what to do (remove one, or give the path), and the restore goes on without a black box
   (ADR-0117, item 5). The same rule as for the candidates of a copy in A0 (ADR-0122): one that is proved, or none.
3. **A volume that is not mounted is mounted by its device and not by `LABEL=`**: the program finds the one device
   with the label, then mounts that device, so the choice never rests on which of two the kernel names first.
4. **Nothing is carried over when the volume changes** (ADR-0124): the copies stay on the old one.
5. **A VM test covers it** (E.20, a row of the list of what the doubles cannot show, ADR-0125): a second disk with
   the label is attached to the VM; the history of a restore is on it after the restore, and after the system disk is
   replaced by a fresh overlay; the copy made before a reboot is there when the reboot comes; and the refusals of
   ADR-0117 item 5 and of item 2 here (read-only disk, full disk, no disk, two disks with the label) are seen on the
   real `mount`. What stays by hand, once: a flash drive mounted by the file manager of the desktop.

### Consequences

- Good: a volume of any type and on any disk works; a flash drive already mounted needs no label; the volume cannot
  be picked by chance.
- Bad: one more form of the setting to explain; the path form leaves the person to choose a place that is not the
  system disk (a path on the system disk does not survive a reinstall, so the program says so when the path is on
  the same file system as the pool).

### Confirmation

`tests/test_blackbox.py` (the label, the mount by device, two volumes, a path, the copy and its failure), `tests/test_progress.py::BlackBoxTests`.
`vmtests/test_black_box.py::BlackBoxTest` (2026-12-12, 515 s): the copy is on a plain ext4 volume found by its label before each reboot, the volume is unmounted after each run, the three runs share one folder, and the history is there on a fresh system disk. The refusals (read-only, full, missing disk, two volumes) are seen by the unit tests only; the VM adds nothing to them.

## What it assumes of the system

- That one device with a label can be found by `blkid -L` or `lsblk -o LABEL` without a secret: not checked on a
  recorded system.
- That `/dev/disk/by-label` and `mount LABEL=` do not choose among duplicates by a rule to rely on: the sources below
  say the choice is undefined or refused, so the program does not use it.
- That the VM can carry a second disk besides the backup disk: it does (`tools/vm.py`, the backup disk is attached
  the same way); a disk that is read-only or small, and `usb-storage` as a device, are QEMU options not yet used by
  the stand.

## Prior art

- Why: supporting; how: prior art.
- **mount(8) and the label ambiguity**: older util-linux refused a duplicate label (`mount: LABEL=… duplicate - not
  mounted`); the bug reports ask for a warning and not a first or last choice
  ([Fedora list 2004](https://listman.redhat.com/archives/fedora-list/2004-March/030707.html),
  [bug 125833](https://bugzilla.redhat.com/show_bug.cgi?id=125833),
  [bug 145762](https://bugzilla.redhat.com/show_bug.cgi?id=145762)). Taken: refuse two, name them. Not found: the
  order of `blkid` or of udev's `by-label` links among duplicates, so it is not relied on.
- **Anaconda**: its logs of a failed install stay in `/tmp` (RAM) and are copied by hand to a mounted flash drive
  ([Red Hat, installation log files](https://docs.redhat.com/en/documentation/red_hat_enterprise_linux/10/install-using_installation_log_files)):
  a place that is the person's, outside the system being installed. Taken: the same idea, done by the program.
  Not found: a built-in "save the logs to the flash drive" step.
- **ADR-0122** (the candidates of a copy in A0): the same rule, proved one or none.

## More Information

ADR-0117 (amended), ADR-0116, ADR-0122, ADR-0124, ADR-0125; E.20, E.19 (the stand), 5.1 (`config set`).
