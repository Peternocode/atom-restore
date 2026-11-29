---
id: ADR-0085
type: decision
status: proposed
decision-makers: [assistant]
tags: [program, architecture, restore]
revisit-when: the user answers, or before step 7 of M13
---

# ADR-0085: Where the other rewrites of the review of M17 go

## Context and Problem Statement

ADR-0084 placed F3, F5, ADR-0083 (M13) and F1, F2 (M18). Left: F4 (one question of the disk answered by three
matching rules, `restore_disk`, `restore_after`, `blockdev`), F6 (the time in names: no rule, no owner, a suffix in
UTC told to the person as local time), and the candidates of the inventory (M17, `tasks.md`, step 4), among them
the comparisons of trees (`fstree`, `compare`) against `rsync -n -a -HAX --itemize-changes`.

## Decision Outcome

Proposed by the assistant (2026-11-29), not yet answered:

- **F4** in M13, before its step 7, so that the one run of every VM test covers it.
- **F6** before step 2 of M15 (the mechanism of the undo must find the names put aside); which clock the names use
  is the user's. It is not a format of the disk: the names put aside are written on the restored system and on the
  host, not on the backup disk.
- **The comparison on `rsync`** is dropped: T-diff (step 5 of M13, ADR-0043) checks the program with `rsync`; a
  program that computes its difference with the same tool would share the error it is checked for.
- The other candidates (python-btrfs, Q27; `findmnt --verify`; import-linter) stay as the inventory left them.

### Confirmation

Pending: the steps of M13 and M15 that carry them out.

## Prior art

- **Independent test oracles** (N-version programming, Avizienis 1985: versions built apart so that their faults
  differ; from knowledge, to check). Taken: the check and the program do not share the tool that computes the result.

## More Information

ADR-0043, ADR-0084, 10.5, 10.7, M17 `review.md`.
