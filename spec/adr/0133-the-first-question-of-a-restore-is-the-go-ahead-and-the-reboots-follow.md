---
id: ADR-0133
type: decision
status: proposed
decision-makers: [assistant]
tags: [restore, cli, questions]
revisit-when: the pool is mounted before the first question (then the screen of ADR-0132 can hold the whole plan); or a person asks for the question of each reboot back
---

# ADR-0133: The first question of a restore is the go-ahead, and the reboots follow it

## Context and Problem Statement

ADR-0132 asks for one screen with the whole plan and one `Apply?`. The code cannot show the whole plan first: the pool
(7.2) must be mounted before the record of the restore exists, the phases build their plans from that record, and the
plan of A0 and of phase A comes after the pool question. The assistant chose how to meet the aim without that screen
(2026-12-13, unasked, so this is `proposed`).

## Decision Outcome

1. The first yes/no of the first run, whichever it is (the pool's when the pool is to be mounted, else the one of A0),
   is `Apply?`, printed after one line that says it is the only question that wants a yes (`Asker` in
   `restore_system.py`). The plans of the pool, A0 and the phases are printed as they run, each before its steps, and
   ask nothing. The answer is kept in the state (`applied`), so the runs after the reboots ask nothing either.
2. The reboots of A6 and B9 follow by themselves after that answer; `--no-reboot` stops there and says when to
   reboot (the VM tests use it to look at a state before the reboot); `--reboot` stays, as the spelling of the default,
   so the disk's README and scripts need no change.
3. The scenario question (`restore or copy? [r/c]`, ADR-0132) follows `Apply?` when the pool is unmounted (the pool's question is the first), and precedes it otherwise; the answer is asked before A0 changes anything.
4. A choice that is not a go-ahead is still asked: the version of the backup to go back to (A3, a download). The
   templates of `/etc` and Flatpak are not: after `Apply?` they are printed with how to change them (`--etc-take`,
   `--etc-keep`, `--flatpak-skip`), since the rules of the spec settle every item (9d).

### Confirmation

`tests/test_restore_*.py` (the first question is `Apply?`, no yes/no after it, the reboot by itself), `tools/graph.py`
(no dead end), the VM tests of the whole chain answer once (`vmtests/scenario.py`: `A_ANSWERS`, `B_ANSWERS`).

## What it assumes of the system

The terminal of the continuation opens by itself at the login (ADR-0118, `test_continue`), so a restart by itself does
not lose the run. Not checked on the real machine (Q41, Q43).

## Prior art

As ADR-0132: Terraform asks once after the plan and has `-auto-approve` for scripts
([tutorial](https://developer.hashicorp.com/terraform/tutorials/cli/apply)). Not searched further for this detail.
Taken: one gate, a flag to skip a step that follows it (`--no-reboot`). Not taken: the plan of the later phases before
the pool, because the record of the restore lives in the pool.
