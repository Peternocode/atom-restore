---
id: ADR-0118
type: decision
status: accepted
decision-makers: [user]
tags: [restore, continuation, rollback]
revisit-when: the first real use of the way back (ADR-0108) after this is built; or the autostart entry is moved elsewhere (E.21)
---

# ADR-0118: The entry of the continuation is written before the copy of A0, and a finished restore says so

## Context and Problem Statement

Q42 (2026-12-09): the person used the way back (ADR-0106), booted the copy of A0 and found a fresh system with no
terminal of the restore; it looked like a dead end, and nothing said that the same command continues.

Cause, found 2026-12-12: the copy of A0 is made by `ostree admin deploy` at A0, and its `/etc` is merged from the
booted `/etc` of that moment. The entry `/etc/xdg/autostart/atom-restore-restore.desktop` is written at A6
(`prepare_continuation`), later, and only into the booted deployment; the new deployment staged by A3–A5 is
finalised at shutdown and gets it. Seen on the host: the entry is in the original deployment (`…​.1`) and the new one
(`…​.0`), and not in the pinned copy (`…​.2`, made 10:24, before the entry).

## Decision Outcome

Decided by the user on 2026-12-12: the entry before A0 ("давай автозапуск до A0"), and the finished-restore line and the
line on the booted copy (confirmed, "да"). The wording and the form are the assistant's.

1. **The entry is written before A0**, so the copy inherits it, whatever the run does after: a boot of the copy opens
   the terminal with the same command as a boot of the new system. The tool's copy in the pool and the entry are made
   by the same function (`prepare_continuation`, E.21) called from the start of the run, not only at A6.
2. **The command of a finished restore says so**: when `outcome.json` (C6) of the recorded run exists, the command
   prints one line, "the restore of <date> is finished; nothing to continue", and exits 0 without opening the disk or
   asking for a passphrase. This is what an entry left in a copy does after the run ends (`remove_continuation`
   removes the entry of the booted deployment only).
3. **What the booted copy shows** is the first line of a continued run of ADR-0116 (the phase, what is left), plus,
   when the booted deployment is the copy, that it is the copy of before the restore and that the command continues
   the restore from the recorded step.

### Consequences

- Good: the way back no longer ends at a fresh system with no word; one mechanism, no write into another deployment
  (`/sysroot` is read-only).
- Bad: an entry exists from the start of the run, also when the run stops before A6 (declined, a failure): the
  terminal opens at the next login with the command that continues or says it is finished; `--abandon` (not decided)
  is the way out.

### Confirmation

Pe`tests/test_wayback.py::WayBackTests` (the entry is there before the copy; a finished restore says so with no disk, by
the pool of the configuration and next to the copy of the tool; the booted copy says what it is). Done on 2026-12-12 for the
three items; the first line of a continued run (phase, what is left) is ADR-0116's and not done; pending: the VM test
of the way back (`vmtests`, E.20) that boots the copy and expects the terminal's command to run (Q41).

## What it assumes of the system

- That `ostree admin deploy` merges the `/etc` of the booted deployment at that moment: seen on the host,
  2026-12-12 (the copy of 10:24 lacks the entry written later, the staged deployment has it); not read in ostree's
  documentation.
- That the copy, booted, runs XDG autostart like any deployment: not checked on a copy.
- That what the command does on the copy before the restore is finished (what it continues from, with the disk and
  the state of the pool) is right: not checked; this is Q41's and the tree of actions' territory.

## Prior art

- Why: supporting; how: prior art.
- **ostree / rpm-ostree**: `/etc` is merged per deployment at deploy (the three-way merge): the behaviour found here;
  not looked up in the documentation yet.
- **XDG autostart** (freedesktop): the entry in `$XDG_CONFIG_DIRS/autostart`, here `/etc/xdg`: as E.21 already has.
- Not taken: a write into the `/etc` of the copy in `/sysroot` (read-only, a remount for one file); a per-user entry
  (gone with the replaced `home`, E.21).

## More Information

Q42, Q41, Q43; ADR-0106, ADR-0108 (the way back), ADR-0116; 7.2, E.21.
