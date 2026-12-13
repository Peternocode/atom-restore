---
id: ADR-0144
type: decision
status: accepted
decision-makers: [user]
tags: [cli, lock]
revisit-when: a refusal of the lock leaves a person not knowing what to do
---

# ADR-0144: A lock held by a stopped command says so

## Context and Problem Statement

On 2026-12-14 a `disk adopt` suspended at its question held the lock; `install` said to try again when it had
finished, which it never would.

## Decision Outcome

Decided by the user on 2026-12-14. When the holder's state is `T`, the refusal adds that it is stopped and to type `fg`
in its terminal (E.12). The program does not end or continue another command.

### Confirmation

`tests/test_lock.py::StoppedHolderTests`.

## What it assumes of the system

The third field of `/proc/<pid>/stat` is the state, `T` for stopped by job control (proc_pid_stat(5)); not checked
on a VM.

## Prior art

Searched 2026-12-14. `apt` names [the process that holds the lock](https://linuxize.com/post/fix-dpkg-lock-error/), as
the program does. No example of saying that the holder is stopped was found.
