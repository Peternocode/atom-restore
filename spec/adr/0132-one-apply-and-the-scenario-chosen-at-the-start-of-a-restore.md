---
id: ADR-0132
type: decision
status: accepted
decision-makers: [user]
tags: [restore, cli, questions]
amends: ADR-0061
revisit-when: a restore that was applied at the start and then needed the person at a screen the rules did not settle; or Q50 shows the choices of `/etc` can be planned before the reboot
---

# ADR-0132: One `Apply?` and the scenario chosen at the start of a restore

## Context and Problem Statement

After the real restore of M12 (2026-12-09) the user found that the only way to finish it was to answer `y` at each
of seven questions (Q44), and that the choices after the reboots (identity, `/etc`, `var`, Flatpak) were never changed
and not understood: their scenario is the restore of this computer, a copy is not one of them (2026-12-13). The questions
asked today (`tests/restore_chain.py`, `tools/graph.py`): `Do this?` for the pool, for phase A and for each part of
phase B, `Make the copy?`, `Reboot now?`, and the templates `Take these? [Y/n]` of the identity, `/etc` and Flatpak.

## Decision Outcome

1. **One `Apply?`** (`[y/N]`, the one irreversible gate), at the start of the first run, after one screen that shows
   the pool, the copy of A0, phase A, the size of the difference, one sum of the space `home` and `var` need against the
   free space of the pool (`context.shortage`, ADR-0129), the way back, and the reboot. The phases after it ask no
   yes/no: B and C print their plans and go on; the reboot is part of the `Apply?` (`--reboot` stays for a run with
   no terminal).
2. **The scenario is chosen on that screen** (before the `Apply?`): `restore` (this computer is the backed-up one, or
   that one is gone: identity `backup`) or `copy` (that one stays in use: `new`); `--identity backup|new` answers it.
   The default from the DMI fields stays as the hint shown with the question (7.4, ADR-0061), not as the answer.
   It is stored; it replaces the template of the identity in B.
3. **After a reboot the choices are not asked** when the rules settle them (the defaults of 7.5, 7.6, E.23 are
   printed as a list); a screen of choices stops the run only for an entry the rules do not settle. `--etc-take`,
   `--etc-keep`, `--var-keep` and `--flatpak-skip` stay for a person who knows what to change.
4. **Not decided here** (Q50): planning `/etc` before the reboot from the staged deployment; it needs a check on a VM of
   what the first boot writes into `/etc`.

### Confirmation

The reference chain of `tests/restore_chain.py` asks one yes/no on its whole way; `tools/graph.py` shows no dead end
after it; `vmtests/test_continue.py` and the VM tests of the whole chain answer once. The order of the
work is step 9 of 10.4.

## What it assumes of the system

The sizes of `home` and `var` of the backup and the free space of the pool are known before the first write: the
checks of ADR-0129 read them from the backup and the pool (checked by its tests on the doubles, not on a VM with a full pool of
the real size). The identity (`restore_var.same_machine`) decides only the rules of 7.5 and 7.6, so choosing it at the
start changes when it is asked, not what it does (checked by reading `restore_var.py`, `restore_system.run_identity`).

## Prior art

Searched 2026-12-13, only in part. Terraform shows the whole plan and then asks once, accepting only `yes`
([the tutorial](https://developer.hashicorp.com/terraform/tutorials/cli/apply)). macOS Migration Assistant makes the
choice of what comes over once at the start, and a conflict of an account gets a choice of replace or rename
([Apple](https://support.apple.com/en-us/102551)). Not searched or not found: apt, dnf, pacman (one question after the
list is known from memory only), Anaconda, Clonezilla, and how a restore tool tells a restore from a clone. Taken: one gate after the whole
plan; the scenario as one choice asked first. Not taken: a gate before each phase (it repeats the first), a guess of the
scenario from the hardware (a move to new hardware has other DMI fields and is a restore).
