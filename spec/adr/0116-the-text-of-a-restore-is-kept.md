---
id: ADR-0116
type: decision
status: accepted
decision-makers: [user]
tags: [cli, restore, log]
revisit-when: a person reads the log of a real restore and finds a line missing; or a restart that is asked for in advance (`--reboot`) costs a person a line they needed
---

# ADR-0116: The text of a restore is kept in the pool

## Context and Problem Statement

Q45 (2026-12-09, the real restore of M12): after `Do this? y` a screen of output scrolls and the machine restarts at
once; nothing can be read, and the program keeps only `state.json` and the difference files. 10.4 step 6 says "the
output of every phase kept"; it is not. Q42 (what to tell after the way back) and Q43 (no C5, no `outcome.json`)
cannot be looked into without it.

Found in the code (`want_reboot`, `progress.py`): without `--reboot` the program already asks `Reboot now?` and the
person reads the screen first. Only `--reboot` (and the continuation after a login, which runs with it) restarts with
no word of warning; that is what `--reboot` says (`apt -y`, `dnf -y`: no pause either).

## Decision Outcome

Decided by the user on 2026-12-12: "yes" to the log and to the first line, and a refusal of a wait before a restart
("nobody does that"), so there is none. The wording and the form are the assistant's, from the prior art below.

1. **A log of the run**: everything `restore system` prints (stdout and stderr, as the person sees it, without the
   rewritten progress line of ADR-0115), the lines of the way back (ADR-0108) among it, is appended to `run.log` in
   the restore's directory of the pool (`.atom-restore-restore/`), each run under a header with the time and the
   command, as apt's `term.log` does. A failure to write the log is said once and does not stop the restore.
2. **The first line of a continued run** says which phase it continues, what is left (for the last phase: that after
   it the terminal does not open again) and where the previous text is (`run.log`). On 2026-12-12 the user found
   the terminal of the continuation opening at every login after the restore, which is by design while the last
   phase is not answered (E.21); the person was not told that this terminal is the last step.
3. **No wait before a restart** asked for in advance; what the booted copy shows is Q42.

### Consequences

- Good: the text of the run survives the restart; Q43 and Q41 can be looked into from the log; `--reboot` stays
  instant.
- Bad: with `--reboot` the person still cannot read the screen before the restart, only the file after; a log that
  is never rotated grows by the text of each run (small: lines of steps, no progress).

### Confirmation

`tests/test_progress.py::RunLogTests` (header, held text, append, stderr, the rewritten progress line not logged, a
failure to write said once, a dry run), `tests/test_continuation.py::ContinuedLineTests` and
`tests/test_restore_system.py::RunLogTests` (the log of a whole restore; the first line of a continued run).

## What it assumes of the system

- That the pool is mounted and writable while the restore runs and again after the restart: `state.json` of the
  same directory was written and read across the restarts of the run of 2026-12-09 (seen on the host in Q41/Q43).
- That stdout of the restore is a terminal when a person runs it, also in the continuation opened at login: not
  checked (Q43 says the terminal opened but showed nothing readable; the cause is not known).

## Prior art

- Why: supporting; how: prior art.
- **apt** (`/var/log/apt/term.log`): the terminal output of each run appended under `Log started` / `Log ended`
  headers, root-only. Taken: the whole text of the run, headers, append. Not taken: capturing through a pty
  (libapt cannot see what is printed before it starts, as its developers say); the program writes its own lines.
- **dnf / dnf5** (`dnf history`, `/var/log/dnf5.log`): the transaction is the record, the log is beside it; `history`
  failing on a read-only `/var/log` ([bug 2164380](https://bugzilla.redhat.com/show_bug.cgi?id=2164380)). Taken: a
  log failure must not stop the work.
- **Anaconda** ([logging](https://fedoraproject.org/wiki/Anaconda/Logging)): logs in `/tmp` during the install,
  copied to `/var/log/anaconda/` of the installed system. Taken: the log stays where the next boot can read it (here
  the pool). Not taken: separate files per topic; one file is enough for a run of this size.
- **shutdown / systemd** (`shutdown +1`): a restart with a count and a cancel exists, but for a restart that is
  asked for with a flag (`apt -y`, `dnf -y`, `pacman --noconfirm`) none of them waits. Not taken: a wait (the user,
  2026-12-12).

## More Information

Q45, Q42, Q43; ADR-0108 (the way back), ADR-0115 (the progress line), ADR-0093; 7.2, E.21, 10.4 step 6.
