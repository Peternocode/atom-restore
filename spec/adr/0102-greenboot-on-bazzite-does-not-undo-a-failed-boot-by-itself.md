---
id: ADR-0102
type: finding
status: proposed
decision-makers: []
tags: [restore, data-safety]
revisit-when: the user reads it; or a newer Bazzite changes greenboot, bootc or GRUB
---

# ADR-0102: On Bazzite 44 greenboot does not bring a failed boot back by itself

## Context and Problem Statement

M15 step 1 (10.7): whether greenboot on Bazzite checks a boot and rolls the deployment back, and whether `/etc`
written into a new deployment leaves the fresh one bootable. Observed 2026-12-05 in the VM on the base `base`
(44.20261012.1, no network) with `vmtests/observe_boot.py` and a required check that fails only in the new
deployment.

## Decision Outcome

What was observed (each once):

- greenboot 0.16.4 is installed and enabled; no layering is needed. Of its checks only the watchdog one runs
  (`DISABLED_HEALTHCHECKS` names the two others), so it does not notice a broken restored system by itself. A script
  in `/etc/greenboot/check/required.d` is run.
- **A staged deployment** (`rpm-ostree kargs`): greenboot armed itself, rebooted until the counter was spent, then
  its rollback (`bootc rollback`) failed: "Updating storage root mtime: update_timestamps: No such file or
  directory"; "Manual intervention required". The system stayed in the failing deployment. `ostree admin status`
  then listed the previous one first; what the next boot would do was not observed.
- **A deployment made at once** (`ostree admin deploy`), `/etc` changed in it alone: greenboot rebooted and then
  stopped ("no next-deployment-id set"). One more reboot, by hand, booted the previous deployment with its own `/etc`
  (GRUB's boot counter), and it passed the check. That choice was not permanent: the failing deployment stayed the
  default and the counter was cleared.
- `/var` is shared: what was written there stayed after the fallback.

Asked inside the failing system, the same day (not in `observe_boot.py`; the scripts were temporary):

- greenboot runs `/etc/greenboot/red.d` at every failed boot, the last (`boot_counter=0`) included.
- `rpm-ostree rollback` and `ostree admin set-default 1` both succeed, but the next boot was the failing deployment
  again: GRUB, with `boot_counter` still set, takes the second entry, which is the failing one after the reorder.
- A `red.d` script that at `boot_counter=0` runs `ostree admin set-default 1`, `grub2-editenv - unset boot_counter`
  and reboots brought the previous deployment back with no one at the machine, and it stayed over one more reboot.

So: `/etc` written into a new deployment leaves a bootable previous one; greenboot's own way back does not work
on this system, a script of one's own does, and the exchange of `var` needs its own.

### Confirmation

No check: a finding. `vmtests/observe_boot.py` repeats the two cases.

## More Information

10.7; ADR-0066.
