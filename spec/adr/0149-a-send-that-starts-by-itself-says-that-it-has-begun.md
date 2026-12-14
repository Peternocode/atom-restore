---
id: ADR-0149
type: decision
status: accepted
decision-makers: [user]
tags: [send, notifications, deferred]
revisit-when: M12 is closed; then it is built
---

# ADR-0149: A `send` that starts by itself says that it has begun

## Context and Problem Statement

On 2026-12-14 the user asked why there is no notification at the start of a `send`. `send` notifies only a success
(E.16), and a failed unit is told by `OnFailure=`. A run from a terminal prints `sending to …`; a run started by
plugging the disk in or by the timer shows nothing until the end, so the person does not know that the disk must stay.

## Considered Options

1. Keep the notifications of the end only.
2. A notification at the start of every `send`.
3. A notification at the start of a run that started by itself (`--if-connected`) (chosen).

## Decision Outcome

An intention of the user (2026-12-14), to be built after M12: a `send` that started by itself notifies that the copy
to the disk is running and the disk is to stay connected. A run typed by a person says so in the terminal already.

### Consequences

- Good: the person knows not to unplug the disk.
- Bad: one more notification for each run that starts by itself.

### Confirmation

Pending: not built; the tests come with the code, after M12.

## What it assumes of the system

That the delivery of the notification of the end (E.13) serves the start too: shown on the development machine for a
service started by udev (`history/plan.md`, Q7); not checked for a start notice.

## Prior art

Searched 2026-12-14, not enough to take or reject anything: no source found says whether Pika Backup, Déjà Dup or
Vorta notify the start of a backup. To be looked at in their own documentation or code before the code here (ADR-0067).
