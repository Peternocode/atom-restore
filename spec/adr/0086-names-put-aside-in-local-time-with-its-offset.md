---
id: ADR-0086
type: decision
status: accepted
decision-makers: [user]
tags: [program, restore, data-safety]
---

# ADR-0086: A name put aside carries the local time with its offset, as btrbk's `long-iso`

## Context and Problem Statement

F6 of the review of M17 (ADR-0085): the suffix of a name put aside (`.before-restore.<stamp>`,
`.interrupted.<stamp>`, the stamp of `/etc` and the accounts) is written by seven modules with `%Y%m%dT%H%M%S`
from a clock in UTC (`cli`), without a mark of the zone, while E.22 tells the person that the times of names are
local, and the snapshots of btrbk (`timestamp_format long`) are named in local time. At UTC+3 a restore at 15:00
puts `home` aside as `….before-restore.20261129T120000` beside `home.20261129T1500`.

## Considered Options

1. Local time with its offset, the form of btrbk's `long-iso`: `20261129T150000+0300`.
2. UTC marked with `Z`: `20261129T120000Z`.
3. Local time without an offset, as btrbk's `long`.

## Decision Outcome

Option 1, proposed by the assistant after the search below and accepted by the user ("да", 2026-11-29): the stamp of
a name put aside is `%Y%m%dT%H%M%S%z` of the local time. It reads by the person's clock and the clock of the
snapshots beside it, and it stays unambiguous across a change of daylight saving time. One owner writes it (with the
other formats of a time, F6); carried out before step 2 of M15 (10.7). Not a format of the backup disk: these names
are written on the restored system and on the host.

Whether btrbk's own names move from `long` to `long-iso` is a change of the disk's format, left as a question for
step 8 of M13 (Q32).

### Consequences

- Good: one clock for every name the person sees; no ambiguity at a change of the time.
- Bad: names written before keep their UTC stamp without a mark; the readers of names put aside (M15) accept both.

### Confirmation

`text` owns the formats (E.10); the policy `time` of `spec/data/policies.json` keeps `strftime` in it
(`test_architecture`), and `tests/test_text.py` checks the formats and the local time.

## Prior art

- **btrbk** `timestamp_format long-iso`, `YYYYMMDD<T>hhmmss±hhmm`, which its manual gives to avoid ambiguous names
  of snapshots made at a change of daylight saving time (btrbk.conf(5), searched). Taken: the form.
- **zfs-auto-snapshot** `--utc`, which NixOS advises because local names give conflicts or times going back at a
  change of the time; **zfs_autobackup** `--utc` (searched). Not taken: a name in UTC does not read by the person's
  clock or the clock of btrbk's names beside it.
- **RFC 3339** (a profile of ISO 8601): a time carries its offset, `Z` for UTC; RFC 9557 (searched). Taken: the
  offset is always written.

## More Information

ADR-0085, E.17, E.22, 10.7, D7.
