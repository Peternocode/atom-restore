---
id: ADR-0138
type: decision
status: accepted
decision-makers: [user]
tags: [safety, space, testing]
revisit-when: a write of data fails for want of space and the person is told something else
---

# ADR-0138: Every command that writes much has a row that says how a full disk is told

## Context and Problem Statement

ADR-0129 item 4 recognises a full disk where the runner makes a `Failure`. The calls that read their own failures
(`check=False`: `flatpak install`, `btrbk`, the manifest of `home`) went past it, and nothing failed when a new write did
the same (the architecture pass of 2026-12-13, finding 2 and rule 2).

## Considered Options

1. Fix the three calls and keep the list in the prose of ADR-0129.
2. A table of the big writes, read by a test (chosen by the assistant).
3. Recognise the full disk in the runner for every call, also `check=False`: the caller still writes the message.

## Decision Outcome

Option 2. `big_writes` of `spec/data/policies.json` names each command that writes much, its modules and who
tells of a full disk: the runner (a checked call) or the module's own note (`runner.full_disk_note`). A write with
`check=False` outside a module that calls the note is a failing test, with named exceptions. The message is that of
`full_disk_note` (E.21). Flatpak's and ostree's own words are recognised beside the kernel's.

### Consequences

- Good: a new big write cannot appear without saying how a full disk is told.
- Bad: the table is built from the first words of a command; a write built another way is not seen.

### Confirmation

`tests/test_architecture.py::BigWrites` (a big write is built only where the table names it; one the runner does
not tell of carries its own note), `tests/test_runner.py` (the note of a full disk).

## What it assumes of the system

That the tools say `No space left on device`, `Not enough disk space` or `min-free-space-` for a full disk: from the
reports cited in ADR-0129; the first confirmed for `btrfs receive` on a VM (E.20), the other two **not checked**.

## Prior art

Searched 2026-12-13: matching the text of stderr and `errno` 28 are what is used; the text is not a sure sign (inodes,
btrfs metadata), so the message keeps the output of the tool. Nothing was found for a table of write calls held by a
test; the form is that of the project's own tables of owners (E.10, ADR-0084).
