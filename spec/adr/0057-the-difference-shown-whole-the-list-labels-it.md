---
id: ADR-0057
type: decision
status: accepted
decision-makers: [user]
tags: [restore, vision]
amends: [ADR-0042, ADR-0043]
---

# ADR-0057: The difference is shown whole, as the system gives it; the list labels it

## Context and Problem Statement

ADR-0042 shows the differences of a restore by name, each with its reason, from one list; ADR-0043 finds the rows of
that list by observation. The user noted (2026-11-27) that a difference named in advance is a classification found by
observation, and that it may not cover the cases of the past or the future: what the list does not name is not shown.
The simpler model the user put forward shows the difference in the structure the system itself gives (paths and
attributes), with no classification to keep.

## Considered Options

1. The named list as ADR-0042 and ADR-0043 have it: the display is the list.
2. Only the difference as the system gives it, no list.
3. The difference shown whole, as the system gives it; each line labelled by the rule that explains it, and a line
   that no rule explains shown as not explained (chosen).

Option 2 alone was weighed and not taken: the restore still needs rules of what it does not transfer (the UUIDs of
`fstab` and `crypttab`, the key file of the disk, `machine-id` on another machine), so the rules exist either way and
unnamed they are the hidden exceptions ADR-0042 removed; at `send` and `install` there is no target to compare with,
so what will not come back can be said only by the rules; a raw difference of a live system is mostly noise, and its
filter is a classification again; with nothing promised T-diff has no unexpected difference to fail on; and the
accounts, the kernel arguments and the image are not files, so their line by line difference hides what they mean.

## Decision Outcome

Option 3 ("Давай компромисс, оформи новой записью с amends"). The display is built from the difference, so it is
complete by construction, and the list stops being the filter through which the person sees it:

- **The list is the rules**: what the program does not transfer on purpose, the `[[exclude]]` of the user, and the
  noise. It decides what the restore does, and it labels the lines of the difference. It is as short as those rules
  are; it does not try to name every case.
- **Where both sides exist** (the plan of `restore system`, and the report after it), the difference between the backup
  and the system it is restored onto is computed and shown as the system gives it: paths and the attributes that
  differ for `/etc` and `var`; by name for the accounts; the kernel arguments and the image as values. Each line under
  the rule that explains it; a line with no rule is shown as not explained, never dropped.
- **Where only the backup exists** (`send`, `install`, the README of the disk), the rules are what is shown, as in
  ADR-0042.
- **T-diff is unchanged** (ADR-0043): in the VM an unexplained difference fails the test. To the person an unexplained
  line is shown, not an error.

ADR-0043 keeps its practices; step 2 of M13 now bounds the rules of the program, not the whole of what is shown.

### Confirmation

Pending: 10.5 steps 4 and 5.

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: core; how: prior art.
- `git status`, `git diff --dirstat`, dust (ADR-0071).

## More Information

ADR-0042, ADR-0043, 10.5.
