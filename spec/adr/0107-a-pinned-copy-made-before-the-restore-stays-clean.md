---
id: ADR-0107
type: finding
status: accepted
decision-makers: [user]
tags: [restore, data-safety]
revisit-when: the user reads it; or the step 2 of M15 is designed
---

# ADR-0107: A pinned copy of the deployment, made before the restore, stays clean and boots

## Context and Problem Statement

Rule 1 of ADR-0106 asks for the previous version intact and in the boot menu. The restore writes into the live `/etc`
of the booted deployment, so that deployment is not the previous version. Observed 2026-12-05 in the VM on `base`
(commands run by hand from a temporary script).

## Decision Outcome

Steps: `ostree admin deploy --os=default --karg-proc-cmdline --retain --not-as-default <booted commit>`;
`ostree admin pin` of it; a marker written into the live `/etc` (for the restored settings); a staged change
(`rpm-ostree kargs`); reboot; `ostree admin set-default` of the pinned one; reboot.

- The pinned copy survived the staged deployment and the reboot, had no marker, was in the boot menu (three entries)
  and booted; its only failed units were those the base has before.
- The marker was in the new deployment and in the one booted before: the live `/etc` as the restore writes it today
  goes to both.
- The `rollback` deployment, greenboot's way back, was the one booted before, with the marker, not the pinned copy: the
  automatic way back does not undo a bad restored `/etc`.
- `/boot` stayed at 246 MiB of 2 GiB with the same kernel in all three; with other kernels (a rebase of phase A) not
  observed.

So rule 1 can be met by a copy made before the first write, with the order of the restore kept. `/var` and `/home`
are not part of a deployment (rule 2).

### Confirmation

No check: a finding; a VM test comes with the code.

## More Information

ADR-0106, ADR-0102; 10.7.
