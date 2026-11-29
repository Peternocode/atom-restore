---
id: ADR-0066
type: decision
status: accepted
decision-makers: [user]
tags: [restore, vision]
amends: [ADR-0042]
---

# ADR-0066: The restore does not break the boot or the stability of the receiving system

## Context and Problem Statement

Model A (ADR-0042) restores the old system except one list of differences: where no rule holds, the backup has the
priority. After step 3 of M13 the user asked whether smartsnap can state, in a machine-readable way, that the boot and
the stability of the receiving system come first and that the backup only fills it with the person's data as far as
that does not harm them. It cannot today: a file of `/etc` that only the old system changed (`dracut.conf.d`,
`modprobe.d`, a unit of the person's), a kernel argument of A5 and the whole of `var` are taken, the check that the
system works runs in the VM tests only, and nothing rolls back by itself; the fresh deployment in GRUB is a way back
for `/etc` by reasoning, not observed, and `var` is shared by the deployments.

## Considered Options

1. Leave it to the list: a rule for each thing found to break the boot.
2. A goal of the program, above model A: the receiving system keeps booting and working; the mechanism is found by
   experiment (chosen).

## Decision Outcome

Option 2 (2026-11-28, "1 и 2": the goal as a decision, the mechanism as a milestone after M13):

- A goal of 2.1: the restore never leaves the receiving system unable to boot or to work; the backup fills it with
  the person's data and settings as far as that holds. Where the two conflict, the receiving system wins, and the
  person is told what was not brought back.
- Model A stays the way the data is chosen; this goal is a check on its result and a way back, not a second list.
- The mechanism is M15 (10.7): first an experiment in the VM (whether greenboot on Bazzite rolls a deployment back,
  and with which checks), then the decisions it supports, each a record of its own. Candidates, not decided: `/etc`
  written into a new deployment so that the fresh one stays in GRUB; checks of the boot and of the work (the target
  reached, no failed unit the fresh system did not have, the user logs in); the exchange of `var` undone when they
  fail; the result as a machine-readable report beside `differences.json`.

### Confirmation

Pending: M15 (`spec/10-plan.md`, 10.7).

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: core; how: prior art.
- Greenboot: required health checks at each boot, a boot counter of the bootloader, `rpm-ostree rollback` after
  failed boots (searched); 2.1 forbids layering).

## More Information

ADR-0042, ADR-0057, ADR-0062, ADR-0065, E.20 (the deletion of `nsswitch.conf`), 2.1, 7.2.
