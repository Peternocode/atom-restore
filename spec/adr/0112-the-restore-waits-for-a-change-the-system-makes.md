---
id: ADR-0112
type: decision
status: accepted
decision-makers: [user]
tags: [restore]
amends: []
revisit-when: the user reads it; or M12, the first wait on a system that updates itself online
---

# ADR-0112: How the restore waits for a change the system makes by itself

## Context and Problem Statement

The tools that change the deployments do one change at a time, and a fresh system online updates itself. 10.4 step 1
(agreed 2026-11-26) says to wait with a message; the form was open. The first form asked `rpm-ostree status` only and
had a limit of 30 minutes. The user (2026-12-06): the update of this host took 21 minutes for 2.3 GB, a limit is a
guess, and what matters is that a flag exists; then: why not the one lock the tools share.

## Considered Options

1. The status of rpm-ostree alone, a limit of 30 minutes (the first form, replaced).
2. The lock the tools share, and the status for the name of the change; no limit (chosen).
3. Stop the update service: names a service of one system (E.10) and may be left stopped.

## Decision Outcome

Option 2, proposed: before `rebase`, `install`, `kargs` and the commands of step A0 the restore asks `lslocks` for a
holder of `/sysroot/ostree/lock` and the daemon for its `transaction`; while either is there it waits, asking every
5 s, says so at once and every 5 minutes, with no limit; Ctrl+C ends it with nothing written. A command refused with
`Transaction in progress` is made again, twice. A dry run does not wait. After the reboot of phase A an update the
system has staged is named in one line and asks for no other reboot.

### Consequences

- Good: no number to guess; any tool built on libostree is seen.
- Bad: a change that never ends is waited for until the person stops it.

### Confirmation

`tests/test_restore_os.py` (the waits), `tests/test_parsers.py::LockHolderTests`; the VM test of 10.4 step 4.

## What it assumes of the system

- `rpm-ostree status --json` names the change in `transaction`, and a second change is refused with `Transaction in
  progress` (VM, Bazzite 44, 2026-12-05): checked.
- While `rpm-ostree kargs` runs, `lslocks` shows `rpm-ostree` holding `/sysroot/ostree/lock`, and nobody when idle
  (VM, Bazzite 45, 2026-12-06): checked. The lock is an open-file-description lock, not an `flock`: a first test with
  an `flock` held nothing and was wrong.
- `bootc` takes the same lock while it pulls and deploys an image, and the status of rpm-ostree shows no transaction
  then: **not checked**. The man page of bootc says it shares the code of rpm-ostree; the journal of this host shows
  `bootc` pulling the image (2.3 GB, 21 minutes); a pull cannot be made in the VM without the network.
- What else acts: `rpm-ostree`, `ostree admin`, `bootc`, the updater of Bazzite (`uupd`, which calls `bootc`). The
  Flatpak and brew parts of an update do not touch the deployments and are not waited for.
- The resource is available for as long as `/sysroot` is: `lslocks` needs no root.

## Prior art

- Why: core; how: prior art.
- GNOME Software, rpm-ostree plugin ([wait for the transaction's end](https://mail.gnome.org/archives/commits-list/2022-May/msg06219.html)):
  waits, and waits again when the call is refused as busy. Taken: both (known from a search's summary of the commit).
- E.12: the program's own lock says who holds it. Taken: the idea of asking the lock.
- `lslocks(8)`: shows the locks of the system. Taken: it is how a lock is seen without taking it.

## More Information

E.21; 10.4 steps 1 and 4; ADR-0113.
