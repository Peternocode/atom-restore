---
id: ADR-0135
type: decision
status: proposed
decision-makers: [assistant]
tags: [restore, progress, questions]
revisit-when: the estimate is far from the real size on a real restore (Q43); or `btrfs receive` reports the size of the stream
---

# ADR-0135: The receive of `home` says about how much is left

## Context and Problem Statement

Q46 (2026-12-09, the user, after the real restore): the person asks for a rate and a time left in the receive of
`home` (B1). ADR-0093 (accepted) counts the bytes beside the stream and shows a share and a time left "only where the
total is known before"; B7 (`var`) has one since M13, B1 had none.

## Decision Outcome

Proposed by the assistant: B1 gets the same line as B7. The total is the size of the backup's `home` that the first run
measures with `du -sb` for the sum of space (ADR-0132, `check_space`; state key `space`), so no second walk of the disk.
The line says "about": the size on the disk is not the size of the stream (shared extents count once in a stream, sparse
files count by their data), so the share can pass 99 and then stays at 99 (`transfer.line`). The text
`Downloading and deploying` is `rpm-ostree`'s own line and is not changed (not ours).

### Confirmation

`tests/test_restore_system.py` (the total reaches `transfer.watch`), `tests/test_transfer.py` (the line with a total).

## What it assumes of the system

That `du -sb` of a snapshot of the backup disk is near the bytes of its stream. Checked on a VM for `var` (7.0 GiB read
against 6.8 GiB measured, 2026-12-13 log of the VM run); not for `home` on a real machine.

## Prior art

`pv` shows an ETA only when it knows the size (`-s`), taken from the file when there is one; `rsync --info=progress2`
estimates the total from the file list and says so by the changing percent; `dnf` shows the rate and the time left from
the size of the packages it knows. Taken: a total from a measurement taken before, "about", a rate from the bytes
counted. Not taken: a total from the stream itself (it is not known before it is sent).
