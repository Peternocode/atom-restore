---
id: ADR-0127
type: decision
status: proposed
decision-makers: []
tags: [cli, restore, signals]
revisit-when: a run ended by a signal leaves a disk open or a lock held; or a command needs a signal that this takes
---

# ADR-0127: A hangup or a terminate ends the run as an exit, so that its cleanup runs

## Context and Problem Statement

The row "closed terminal" of E.20 (ADR-0125, found by the sweeps of ADR-0120): a terminal closed by the person (SIGHUP)
or a `kill` (SIGTERM) ends Python at once, without the `finally` and `with` blocks that close what the run opened. The
restore opens the backup disk read-only and mounts it (`restore_disk.opened`, E.21 promises to close it "also on an
error"); a closed terminal leaves it open and mounted, and the next run finds a disk that is open already. The program
handled only SIGINT (`KeyboardInterrupt`, `cli.main`).

## Decision Outcome

Chosen by the assistant while closing the dead ends (AFK, 2026-12-12), not yet answered by the user.

1. **`main` turns SIGHUP and SIGTERM into an exit** (`SystemExit` with 128 plus the number, the shell's convention: 129,
   143) for the time of the command, so that the cleanup of every `with` and `finally` runs, and puts the old handlers
   back afterwards. SIGINT stays as it is. It is done only in the main thread (where a handler can be set).
2. **No cleanup of its own in the handler**: the handler only raises; what is closed is closed by the code that opened
   it (E.10, one owner per resource), as it is on an error.
3. **A child that is still running is not waited for here**: a hangup reaches the foreground processes of the terminal
   by itself; after a `kill` of the program alone the child may run on while the program unwinds, and `cryptsetup close`
   can then fail as busy: the close is not retried, and the next run says the disk is open (E.21).

### Consequences

- Good: a closed terminal or a `kill` leaves the same state as an error: the backup disk closed, the lock released, the
  state of the restore as the last record wrote it (a rerun continues, E.21).
- Bad: a signal during a write between two commands ends the run there, like an error does; SIGKILL and a power cut stay
  (the sweeps of ADR-0120 cover those). The close after a `kill` may fail as busy (item 3).

### Confirmation

Pending: the code is written and its tests pass (kept in `git stash`, 2026-12-12), but `signal` is a module the program does not
import yet, and the records of E.5 (`tests/fixtures/environment-*.json`, never written by hand) must be made again on
each recorded system first, which needs the VM bases: they are gone since the wipe of 2026-12-09. The tests:
`SignalTests` in `tests/test_cli.py`: each of the two signals ends the command with 129 or 143 after its cleanup ran;
the handlers of the caller are back afterwards; nothing is changed off the main thread.
The row "closed terminal" of E.20 stays until a VM test closes a real terminal: `none yet`.

## What it assumes of the system

- That the kernel sends SIGHUP to the foreground process group of a terminal that is closed, and that a `kill` sends
  its signal to the one process: both standard (signal(7)); not checked on a recorded system.
- That `cryptsetup close` of a mapping whose mount was released succeeds: seen in every VM run that ends normally.

## Prior art

- Why: supporting; how: prior art.
- **git** (`lockfile.c`, `sigchain.c`): lock files are removed on SIGINT, SIGHUP, SIGTERM and SIGQUIT, and a test
  checks that a SIGTERM leaves no `index.lock`
  ([commit "rollback lock files on more signals than just SIGINT"](https://git.lorimer.id.au/gitweb.git/diff/ad5fa3cc0e115a8b111868af2f727322feb144cb)); the
  handler does the cleanup, pops itself and raises the signal again. Taken: the set of signals and the test of what
  stays. Not taken: the cleanup in the handler (a handler in Python runs between instructions of the main thread, so
  raising and letting the owners close what they opened is simpler and keeps one owner per resource).
- **Python `signal`**: a handler that raises `SystemExit` is the usual way to make SIGTERM run `finally` blocks. Not
  checked here against its documentation text; the test shows the behaviour on this interpreter.
- **rsync**: cleans its partial files on SIGINT, SIGTERM and SIGHUP: not found in a source read; named as the same
  idea only.

## More Information

ADR-0125 (the list of gaps), ADR-0120, ADR-0119; E.20 (the row "closed terminal"), E.21 (the disk closed also on an error), 8 (exit codes).
