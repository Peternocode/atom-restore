---
id: ADR-0063
type: decision
status: accepted
decision-makers: [user]
tags: [restore]
---

# ADR-0063: The password of the user and the way `var` is built, in the restore by the list

## Context and Problem Statement

Step 3 of M13 (`spec/changes/m13-list-of-differences/tasks.md`) left two questions to the user: whether the password
hash of the user is taken when the accounts are merged, and how `var` becomes "the whole of the backup except the
rows" (ADR-0042, model A).

## Considered Options

- Password: the backup's hash, or the one set in the installer (then a row of the list).
- `var`: `btrfs receive` of the backup's `var` and the paths of the rows copied in from the fresh `var`; or the fresh
  `var` snapshotted and everything of the backup except the rows copied over it, as B7 does today.

## Decision Outcome

Asked 2026-11-28 with the template of questions; the user chose the recommended option of both:

- **The backup's password hash** is taken: the restored system is the old one, and the old password works as before.
  The password typed in the installer stops working after the restore, and the plan says so.
- **`var` is received**: the backup's `var` snapshot is received from the disk (as B1 does for `home`), made
  writable, and the paths of the rows of `var` are copied into it from the fresh `var` with reflink. `var` keeps a
  parent with the target, so the first `send` after a restore is incremental; the SSD writes the same as before.

### Confirmation

Pending: parts (b) and (c) of step 3 of M13 (`spec/changes/m13-list-of-differences/tasks.md`), then the VM tests of
step 7.

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: core; how: prior art.
- Migration Assistant: an account of the same name renamed or replaced (searched); taken: the old account wins on
  the same name.

## More Information

ADR-0042, ADR-0057, ADR-0061, 7.4, 7.5, 10.5.
