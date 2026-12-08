---
id: ADR-0115
type: decision
status: accepted
decision-makers: [user]
tags: [cli, output]
revisit-when: a person finds a step silent or noisy; or a new step that walks, hashes, copies or downloads the person's data
---

# ADR-0115: A step whose length grows with the person's data shows that it runs

## Context and Problem Statement

M12 step 5, the host, 2026-12-08: `restore system --dry-run --device` printed `Backup: …` and then nothing for minutes;
the person asked whether it had hung. It was computing the whole difference (7.8): every entry of `var` on both sides
and every entry of `/var/home`. ADR-0093 gave a line to the transfers of `btrfs receive` only; the other steps whose
length grows with what the person has (a walk of a tree, a hash, a copy, `du`, a download of the image) stay silent.

The user (2026-12-08): "очевидно такие строки статуса нужны на каждый шаг который занимает сколь-бы то нибыло
значительное время и зависит от нагрузки пользователя, сверь с практиками".

## Decision Outcome

The rule is the user's; its form below follows the prior art (chosen by the assistant, the same day).

- **Which steps**: each whose length grows with the person's data or the network, not with the program's own
  files: walks of `home`, `var` and the trees of `exclude` and `differences`, the sizes of subvolumes, copies (`cp`),
  `du`, `btrfs filesystem du`, the manifest of `home`, the downloads and changes of `rpm-ostree`. The transfers keep
  their line with bytes and rate (ADR-0093).
- **One mechanism**, `activity` (core, E.10): `with activity("comparing the backup with this system", "entries")`
  around the step, `add()` as it goes when it can count; a command of the runner names its step with `what=`.
- **On a terminal** (stderr is a TTY), once the step has run 1 s: one line on stderr, rewritten every second, with
  what, the count so far when there is one, and the time; cleared at the end. No share and no time left: the total
  is not known before (pv).
- **At the end**, on a terminal or not: a step that took 1 s or longer prints one line on stdout with its count and
  time, which the journal keeps (restic: a summary, no progress lines in a log). A quicker step prints nothing of
  this (git: delayed progress).

### Consequences

- Good: no step of the person's data is silent for longer than a second on a terminal; the journal shows how long
  each long step took.
- Bad: the lines of a long step are one more kind of output beside the plan; a step that does not count shows only
  its time.

### Confirmation

`tests/test_activity.py`: the line after the delay on a terminal only, cleared at the end, the end line after the
delay in both cases, none for a quick step or a failed one;
`tests/test_runner.py::RunnerTests.test_a_long_step_named_by_what_is_shown_while_it_runs`; `tests/test_fstree.py::SeenTests`:
the walks count what they see. Which steps are named is checked by reading the code (the list above), not by a test.

## What it assumes of the system

- That stderr is a terminal exactly when a person watches: true for `sudo atom-restore …` in a terminal and false for
  the timers (journal) and a pipe; checked by use on the host (the line of `btrfs receive`, ADR-0093).
- That a line with `\r` and `ESC [K` is rewritten in place: every terminal of the family (Konsole, Ptyxis, the VT);
  checked in Konsole on the host by ADR-0093 only.

## Prior art

- Why: supporting; how: prior art.
- **clig.dev** ([Robustness](https://clig.dev/#robustness-guidelines)): "Responsive is more important than fast …
  print something to the user in <100ms"; "If your program displays no output for a while, it will look broken";
  show progress for long operations, no animations when stdout is not a terminal. Taken: the rule and the terminal
  only. Not taken: a line within 100 ms for every step: a quick step would flicker.
- **Nielsen, response times** ([NN/g](https://www.nngroup.com/articles/response-times-3-important-limits/)): after
  1 s a person notices the wait, 10 s is the limit of attention, longer needs an indicator of progress. Taken: 1 s as
  the delay.
- **git** (`start_delayed_progress`, [progress.c](https://code.googlesource.com/git/+/HEAD/progress.c);
  `GIT_PROGRESS_DELAY`, 2 s by default): progress only for a step longer than the delay, only on a terminal
  (`isatty(2)`), a count and "done" at the end. Taken: the delay and the count. Not taken: 2 s, as Nielsen's 1 s is
  where the wait is noticed.
- **restic** ([manual](https://restic.readthedocs.io/en/latest/manual_rest.html)): off a terminal no progress "to not
  fill your logs", a summary at the end; "scanned N directories, M files" while it walks. Taken: the summary line, and
  a count of entries for a walk.
- **pv**: no time left without a size. Taken (as ADR-0093).
- **apt** ("Reading package lists... Done"): the name of the step, then its end. Taken: the name of the step first in
  the line.

## More Information

ADR-0093 (the transfers), ADR-0095 (stderr), ADR-0067; 8; E.10.
