---
id: ADR-0036
type: decision
status: accepted
decision-makers: [user]
tags: [scope, vision]
---

# ADR-0036: smartsnap backs up and restores the working state; btrbk and the system's tools are its engines

## Context and Problem Statement

Section 1 called smartsnap "a thin command-line wrapper around btrbk". D1 still holds (btrbk does the snapshots,
transfer and retention), but most of the code (about 5800 lines, btrbk has 7277) does what btrbk does not do at all:
the restore onto a fresh installation (about 1600 lines), the LUKS backup disks, the exclusions, the install, the
capture. The user asked whether "thin" was still right and proposed a wording (2026-11-26).

## Considered Options

1. "A thin command-line wrapper around btrbk" (as it was).
2. The user's wording: "smartsnap — инструмент резервного копирования и восстановления ОС семейства Fedora atomic
   desktop с приоритетной поддержкой Bazzite. btrbk в нём движок снапшотов, передачи и retention (D1); инструмент
   совмещает то, чего btrbk и ostree/bootc не делают по отдельности."
3. That wording with three corrections (chosen): Bazzite is supported and the family is a secondary goal (2.3,
   ADR-0004), not a family supported with a priority; "the working state" instead of "the OS", since rolling back the
   image is a non-goal (2.2); "does what neither does" instead of "combines", since most of it is done by neither. And
   the image engine named by its role, not by `rpm-ostree`: on bootc's composefs backend (Q25) there is no ostree, and
   the vision should not change with that question.

## Decision Outcome

Option 3, accepted by the user ("да, запиши вижн так"), as written in section 1. D1 is made precise: btrfs is called
directly only where btrbk has no function (B1 of the restore).

### Confirmation

No check: a statement of scope. What it rests on is held by the checks of 2.3 (`tests/test_preflight.py`) and the
table of owners of E.10 (`tests/test_architecture.py`).

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: core; how: own (needs its own).
- The vision.
