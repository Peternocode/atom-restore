---
id: ADR-0110
type: decision
status: accepted
decision-makers: [user]
tags: [backup, systemd]
amends: []
---

# ADR-0110: The units are in /etc, and a file in /run holds the backups

## Context and Problem Statement

The timers did not start after a reboot: their units were in `/usr/local`, below `/var` (10.4). They had been moved
there so that `systemctl mask --runtime` would keep the program away from a disk worked on by hand.

## Considered Options

1. A: units in `/etc`; the send service has `ConditionPathExists=!/run/atom-restore.hands-off` (chosen).
2. B: units in `/etc`; the person writes a runtime drop-in with the same condition and reloads systemd: three steps,
   and without the last one the disk looks held and is not.
3. Keep the units in `/usr/local`: systemd.unit(5) forbids it for a separate file system.

## Decision Outcome

A, proposed by the assistant and accepted by the user ("да", 2026-12-05). `status` says that the file is there; the
README of the disk and the message of `send` name both commands.

### Consequences

- Good: the timers start at a boot; one command to hold, one to release, gone at a reboot.
- Bad: the name of the file is the program's own convention, not systemd's; `send` typed by a person still runs.

### Confirmation

`tests/test_render.py::UnitsAtBootTests`; `vmtests/test_hands_off.py`, the timers after a reboot included.

## Prior art

- Why: core; how: prior art.
- `ConditionPathExists=!` of systemd.unit(5): 52 services of Bazzite 45 use it, most of them as "done already" marks.
- `/run/nologin` (shutdown(8)): a file in `/run` that forbids something until it goes or the machine restarts.
- Backup programs: one search found switches in their settings and no file of this kind; `cloud-init.disabled` and
  Debian's `sshd_not_to_be_run` were named from memory and not verified.

## More Information

E.8, 9.2; ADR-0109.
