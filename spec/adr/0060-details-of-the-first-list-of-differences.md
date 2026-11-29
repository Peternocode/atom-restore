---
id: ADR-0060
type: decision
status: accepted
decision-makers: [user]
tags: [restore, disk-format]
---

# ADR-0060: Details of the first list of differences

## Context and Problem Statement

Step 1 of M13 (10.5) wrote the list of differences (E.23). The plan named two values of who decided, `user` and
`program`, and gave no reasons for the directories of `var` that are never taken (7.5 listed them without one). The
assistant chose the following while writing it; the user accepted them (2026-11-28, "ADR-0060 одобряю").

## Decision Outcome

- **A third value of `by`, `system`.** A nested subvolume that no `[[exclude]]` names was made by another program
  (`var/lib/machines` by systemd): neither the person nor smartsnap decided that it is not in the snapshots, so
  calling it either would be untrue. Its row says so, and why it is not in the backup (3.1).
- **The reasons of the rules of `var`** (E.23) are the assistant's words for groups that had none: the state of the
  image's updater and of systemd belongs to this installation; `lib/rpm` and `lib/selinux` are symlinks (3.2); caches
  and temporary files hold nothing of the person's; `home` is the mount point of the subvolume `home`. The reasons of
  `/etc` are shortened from the column "Why" of 7.6. Step 2 checks the rules themselves against fresh installations.
- **The patterns moved unchanged**: the tables of 7.6 (`restore_etc.NEVER_GROUPS`) and 7.5 (`restore_var.NEVER`) are
  now `differences.ETC_RULES` and `VAR_RULES`, so the restore behaves as before; the groups of `var` were made from the
  flat list of 7.5.

### Confirmation

`tests/test_differences.py`.

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: core; how: own (needs its own).
- ADR-0042.

## More Information

ADR-0042, ADR-0057, E.23, 10.5.
