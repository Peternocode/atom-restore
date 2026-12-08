---
id: ADR-0104
type: finding
status: accepted
decision-makers: [user]
tags: [restore, data-safety]
revisit-when: the user reads it; or the step 2 of M15 is designed
---

# ADR-0104: How the stock rollback of this family fails

## Context and Problem Statement

After ADR-0102 the user asked what classes of failure the stock way back has, to say what the restore protects
against: its bugs are fixed upstream one by one. Searched 2026-12-05 in the trackers of greenboot-rs, bootc, ostree,
rpm-ostree and Bazzite; the reports were read in part (title and first lines) and not reproduced, except bootc #2687.

## Decision Outcome

| Class | Examples |
|---|---|
| The way back is never armed, or its command fails | greenboot-rs #217, #218 (closed), #106, #112 (closed); bootc #2687 |
| The failure is before userspace, so nothing counts it | greenboot-rs #232 (open); Bazzite #6453 (stops before the disk passphrase) |
| A check never ends, or the counter cannot be written | greenboot-rs #83 (open), #220 (open) |
| A healthy system is rolled back | greenboot-rs #219 (open) |
| The previous deployment or its metadata is damaged | bootc #1968, rpm-ostree #5643 (open) |
| The checks pass and the person cannot work | Bazzite #6408, #6418 (black screen, a manual rollback fixes it) |

Proposed reading, a choice of the assistant:

- The stock way back is a convenience, not the guarantee. The program does not work around its bugs.
- The guarantee should not depend on it: the previous deployment stays intact, and in the boot menu, where the person
  can choose it; what was exchanged in `var` and `home` stays aside (D7) with a written way to put it back that works
  from that deployment.
- The program checks the outcome, not the mechanism: after the restart it says which deployment booted, whether the
  checks passed, and whether that is what was expected; a rollback of a healthy system is then seen too.
- Not covered by any check: a system that passes and cannot be used. The way back stays in the person's hand.

### Confirmation

No check: a finding.

## Prior art

Searched 2026-12-05 for models of the four rules of the proposed reading, after they were proposed (the user asked
for them).

- Intact previous version: Android [A/B updates](https://source.android.com/docs/core/ota/ab), the running slot is
  not written by an update and is the fallback. Taken: the rule.
- Nothing deleted: SUSE [snapper](https://documentation.suse.com/sles/12-SP5/html/SLES-all/cha-snapper.html)
  snapshots the state before a rollback. Taken: the rule; it is D7 already.
- The outcome checked: Android marks a slot successful only after checks of the new boot (the same page). Taken:
  checks after the restart. Not: the automatic fallback as the guarantee.
- Limits stated: NixOS, a rollback does not bring back mutable state (secondary sources only, e.g.
  [a blog](http://blog.jinli.io/en/p/nixos-5-the-lifecycle-of-a-change-evaluate-build-activate-and-verify/)). Weak.

## More Information

ADR-0066, ADR-0102, ADR-0103; 10.7.
