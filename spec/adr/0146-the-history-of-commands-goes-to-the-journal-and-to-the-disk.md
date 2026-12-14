---
id: ADR-0146
type: decision
status: accepted
decision-makers: [user]
tags: [history, journal, blackbox]
revisit-when: the history lacks what was needed to explain a failure, or is lost with a system disk
---

# ADR-0146: the history of commands goes to the journal and from there to the disk

## Context and Problem Statement

On 2026-12-14 what had been run on the host (install, adopt, send) could only be read from the log of `sudo`; a change
of a setting is recorded nowhere. The user asked for a record of the work of the program, backups and changes of
settings included, that outlives the system and helps testing.

## Considered Options

* An own file of JSON Lines with `id` and `prev` per line.
* The system journal as it is, exported as `journalctl -o json`.
* CloudEvents, OCSF, the log model of OpenTelemetry.

## Decision Outcome

Decided by the user on 2026-12-14 ("да, записывай и делай"): the journal. Spec 5.6, "History of commands". No `prev`:
the restore writes which snapshot it restored from.

### Consequences

- Good: no format of our own; the journal is inside `var`, so a snapshot holds it too.
- Bad: the journal is rotated by size; what goes before a `send` is lost to the disk's copy. What ran after the last
  `send` is lost with the system disk.
- Bad: the black box is not encrypted, and `ARGS` and `ERROR` name files.

### Confirmation

`tests/test_history.py`; `vmtests` of send and of the black box.

## What it assumes of the system

- `logger --journald` and `journalctl --cursor`-options are on the flagship: checked on the host on 2026-12-14.
- `/var/log/journal` is not a subvolume of its own on the host (inode, 2026-12-14).
- `--after-cursor` with a cursor the journal does not have reads by time and may repeat entries: seen on the host on
  2026-12-14 with a made-up cursor. After a real reinstall it was not checked.

## Prior art

Search of 2026-12-14, results only, pages not opened. Taken from `man journalctl`: `--all` (else fields over 4096
bytes are `null`), `--after-cursor`. `--cursor-file` not taken: it moves when the entries are read, not when they are
stored, so the cursor is that of the last line of the file. Taken from `systemd.journal-fields`: `MESSAGE_ID`, fields
of an application without a leading `_`. Jujutsu's operation log and PostgreSQL's timeline history (a parent per
record; the point of a fork written down): the point of the fork is what is taken. CloudEvents is an envelope only,
OCSF and OpenTelemetry serve central collection: not taken.
