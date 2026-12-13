---
id: ADR-0137
type: decision
status: accepted
decision-makers: [user]
tags: [publication, testing]
revisit-when: a stage is about to be left, or a blocking defect is found by someone else
---

# ADR-0137: The program goes out in stages, each with its exit written beforehand

## Context and Problem Statement

Q27: the repository is to be public. Opening it and asking people to try a program that replaces `home` and `var` are
different risks. Nothing says who is asked to test, when the circle widens, or what stops it.

## Considered Options

1. Open the repository and announce it in one step, with instructions for testers.
2. Stages with exit criteria, the announcement only at a late one (chosen).
3. Stay private.

## Decision Outcome

Decided by the user on 2026-12-13 ("yes", translated from Russian): option 2. Opening the repository (marked as not released) is not an announcement and may come first.

| Stage | Who runs it | Exit to the next |
|---|---|---|
| 0, dogfooding | the author, the real machine (M12) | one full round to C6; Q41 and Q43 closed |
| 1, alpha | a few invited people, a VM or a spare machine only | three full rounds by others, no loss of data |
| 2, beta | a public call, a pre-release with `build/atom-restore` | rounds on different hardware, no blocking defect open |
| 3, release | anyone | the criteria of beta held for one month |

A **blocking defect** is a loss of data, a system that does not boot, or a way back that does not work. When one is
found, invitations stop and the build is marked as bad until it is fixed.

No release before stage 2. A tester's instructions and a form for reports are written when stage 1 is near.

The numbers (three rounds, one month) were proposed by the assistant and accepted with the stages.

The rest of Q27, decided by the user the same day: the licence is MIT; the copyright line and the author name are
`Peternocode`; the public history is the rewritten one, with the GitHub noreply address, in a new repository; paths
with the user name stay; `history/q49-corrections.md` keeps its list of messages; Discussions are on and pull requests
are accepted. The rewrite changed the author and committer only: the other identifiers of the development machine that
Q27 lists stay in the tree and the history.

### Consequences

- Good: the risk to other people's data widens only after a written condition is met.
- Bad: the public call comes late, and stage 1 depends on finding people by hand.

### Confirmation

No check: a rule for publication and release.

## What it assumes of the system

Nothing of a system. That a few people can be found for stage 1 is not checked.

## Prior art

A search of 2026-12-13, not deep; no formal testing programme of a small backup tool was found.

- Release life cycle (alpha, beta, release candidate; closed and open betas): taken, the widening circle. Not taken:
  a release candidate as a stage of its own.
- Exit criteria written before testing starts (a testing vendor's article): taken.
- Fedora Test Days (instructions with test cases, results recorded apart): taken for stage 1 and 2, the instructions
  and the form. Not taken: announced days, mailing lists.
- BorgBackup 2.0 betas (a plain warning against real backups): taken, the pre-release label.
