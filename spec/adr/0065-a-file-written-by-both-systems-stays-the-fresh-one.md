---
id: ADR-0065
type: decision
status: accepted
decision-makers: [user]
tags: [restore]
amends: [ADR-0062, ADR-0064]
---

# ADR-0065: A file of `/etc` written by both systems stays the fresh one, as a rule of the list

## Context and Problem Statement

Step 3 of M13 restored `/etc` by the `config-diff` of the backup and took every entry `A` or `M` that no rule holds
(ADR-0062, ADR-0064). The user asked how a missing rule would show: a file the new system writes itself, of which no
rule knows, gets the old system's version; after the restore it equals the backup, so neither the report of step 4
nor T-diff sees it, and only the observation of installations before a release would have found it. The user asked
whether the fresh system's files could have priority, except those the person decided.

## Considered Options

1. Keep ADR-0064: the backup's version of every entry `A`/`M` outside the rules.
2. A rule that is a condition of the structure, not a list of paths: an entry in the `config-diff` of both systems
   whose content differs stays the fresh one, shown with what differs and switchable to the backup's (chosen).

## Decision Outcome

Option 2 ("да, записывай новым ADR и переделывай", 2026-11-28):

- The conflict is only where both systems wrote the same file: an entry only in the old diff is the person's and is
  taken; one only in the fresh diff is the system's and stays. The rule `written by both systems` of E.23 holds for
  the entries of both diffs that differ, decided from the two `config-diff` at the restore; no list of paths.
- Its mistakes are visible: a change of the person kept out by it leaves the restored file different from the backup,
  which the report of step 4 and T-diff show as a line of this rule; the old file is in the backup. The mistakes of
  option 1 were invisible.
- The person's change of a file the system writes too (the DNS server in a network profile) is not taken by default;
  the plan of B6 shows the file with the keys that differ, and one switch takes the backup's. The choices of the
  installer (`localtime`, `locale.conf`, the keyboard) stay the fresh ones: the person made them minutes ago, so the
  list of known user settings of 7.6 before M13 is not brought back.
- The rules of the identity of the computer come first: when the identity of the backup is kept (ADR-0061),
  `machine-id`, `hostname` and the ssh host keys are taken although both systems wrote them.

### Confirmation

`tests/test_restore_etc.py`, `tests/test_differences.py`; the VM tests of step 7 (`vmtests/test_restore.py`).

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: core; how: prior art.
- The three-way merge of `/etc` by ostree: a changed file is kept, an unchanged one follows the new default
  (searched); taken: what one side changed wins; not: ostree's local side winning on both (here the fresh one wins).

## More Information

ADR-0042, ADR-0057, ADR-0061, ADR-0062, ADR-0064, 7.6, E.23.
