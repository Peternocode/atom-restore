---
id: ADR-0102
type: finding
status: accepted
decision-makers: [user]
tags: [restore, data-safety]
revisit-when: the user reads it; or a newer Bazzite changes greenboot, bootc or GRUB
---

# ADR-0102: greenboot rolls back on Bazzite 44 once /sysroot/ostree/bootc exists

## Context and Problem Statement

M15 step 1 (10.7): whether greenboot on Bazzite checks a boot and rolls the deployment back, and whether `/etc`
written into a new deployment leaves the previous one bootable. Observed 2026-12-05 in the VM on the base `base`
(44.20261012.1, greenboot 0.16.4, bootc 1.16.13, freshly installed, no network), with a required check that fails only
in the new deployment.

## Decision Outcome

- greenboot is installed and enabled; no layering is needed. Only its watchdog check runs by default, so a broken
  restored system needs checks of the program's own, in `/etc/greenboot/check/required.d`.
- **Staged deployment, fresh install:** greenboot counted the failed boots, then its `bootc rollback` failed
  ("update_timestamps: No such file or directory") and the system stayed in the failing deployment. This is bootc
  [#2687](https://github.com/bootc-dev/bootc/issues/2687): `/sysroot/ostree/bootc` is missing until a `bootc
  upgrade` or `switch` has run. Fixed upstream 2026-12-05; not in this image. The development machine
  (45.20261203) has the directory.
- **The same with the directory made first:** greenboot rolled back, rebooted, and the previous deployment passed.
  Nothing of the program is needed for the way back.
- greenboot arms its rollback for a staged deployment only. A deployment made at once (`ostree admin deploy`) gets
  none ("no next-deployment-id set"); GRUB's counter gave the previous one after one more reboot by hand.
- `/etc` written into the new deployment alone left the previous one clean. `/var` is shared, so the exchange of
  `var` still needs its own undo.

So the restore stages its deployment and sees that the directory is there. A first version of this record (same day)
said greenboot's rollback does not work on Bazzite and led to a proposed script of the program's own (ADR-0103,
removed): the failure was taken for greenboot's before it was looked up.

### Confirmation

No check: a finding. `vmtests/observe_boot.py` repeats the failing case.

## More Information

10.7; ADR-0066.
