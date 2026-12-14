---
id: ADR-0148
type: decision
status: accepted
decision-makers: [user]
tags: [exclude, cli]
revisit-when: a person needs to drop the record of a subvolume and keep it, or to remove an exclusion nothing recorded
---

# ADR-0148: `exclude remove` is the reverse of `exclude add`

## Context and Problem Statement

On 2026-12-14 the user asked where the hints say how to remove an exclusion. Nowhere: there was no command, and
`config.json` is written by commands only (E.10), so undoing one meant moving the data and editing the file by hand.

## Considered Options

1. Document the manual way.
2. A command that only drops the record: the directory stays a subvolume and stays out of the backups.
3. A command that turns the subvolume back into a directory and drops the record (chosen).

## Decision Outcome

Decided by the user on 2026-12-14 ("да" to the explained proposal): `exclude remove <path>` makes the directory a
plain one again with the checks of `add` and drops the record. `exclude add` and `check` name it.

Chosen by the assistant while building, not put to the user: only a recorded path is accepted; no confirmation
question (nothing is lost and `add` undoes it); no `--keep-old`.

### Consequences

- Good: an exclusion can be undone with the program, and the content is in the backups again.
- Bad: a directory with the no-CoW flag is copied for real and needs the space; its files lose the flag.

### Confirmation

`tests/test_exclude.py::RemoveTests`. No VM test calls the command.

## What it assumes of the system

Measured on the development machine, 2026-12-14 (E.9): `mv -T --exchange` swaps a plain directory with a subvolume,
`rm -rf` removes the emptied subvolume, `cp --reflink=auto` copies out of a no-CoW directory. Who else acts on the
directory: programs that use it, refused by the check of `/proc` before and right before the exchange, and the second
comparison.

## Prior art

Searched 2026-12-14. [`tmutil(8)`](https://keith.github.io/xcode-man-pages/tmutil.8.html): `removeexclusion` is the
pair of `addexclusion`. Taken: the pair of commands. For turning a nested subvolume back into a directory no tool was
found; the way known from the btrfs list is to copy and replace, as `add` does in the other direction.
