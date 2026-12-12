---
id: ADR-0093
type: decision
status: accepted
decision-makers: [user]
tags: [cli, send, restore]
revisit-when: a person runs a send or a restore and finds the progress wrong
---

# ADR-0093: The progress of a long transfer, counted beside the stream, not in it

## Context and Problem Statement

M16 step 1 (10.8, ADR-0068). Two operations move tens of GB through `btrfs send | btrfs receive`, and both are silent
while they run (checked 2026-12-01 in the code):

- **`send`** prints "sending to …", then nothing until btrbk's summary: btrbk runs the transfer, and the runner
  captures its output (`snapshot.btrbk`). btrbk's own `--progress` needs `mbuffer` (btrbk 0.32.7: "Found option
  "--progress", but required executable "mbuffer" does not exist"), which the images do not have.
- **`restore system`** prints the step (B2 `home`, B7 `var`) and nothing while the program's own pipe
  (`Runner.pipe`) runs.

clig.dev: "If your program displays no output for a while, it will look broken." A restore is the moment a person is
least able to tell a slow transfer from a hung one.

## Decision Outcome

Proposed (2026-12-01, the assistant, M16 step 1); the experiment below chose counting beside the stream; accepted by
the user on 2026-12-12 ("да"). Built as
the module `transfer` (E.10, E.21).

- **Counted beside the stream.** The program reads how many bytes `btrfs receive` has read, from
  `/proc/<pid>/io` (`rchar`), once a second; the stream itself goes from `btrfs send` to `btrfs receive` through the
  pipe of the system as today. The same reading serves `restore system` (its own pipe) and `send` (the `btrfs receive`
  that btrbk starts, a child of btrbk). Nothing is put into the path of the data, which is the part the program must
  not break (2.1).
- **On a terminal** (stderr is a TTY): one line rewritten in place, with what is being received, the bytes so far
  and the rate; a share and the time left only where the total is known before (pv: no ETA without a size). The line
  is cleared at the end and the step goes on as before.
- **Not on a terminal** (the timer's `send`, a pipe): no progress lines (restic's default for a non-interactive
  console); one line at the end of each transfer with its size, its time and its rate, which the journal keeps.
- **If the experiment shows that `rchar` does not follow the stream** (a receiver that does not read with `read`
  is not counted, as `cat` with `copy_file_range` is not): the restore's pipe gets a relay in the program
  (`os.read`/`os.write` of 64 KiB), measured below, and `send` keeps btrbk's silence with the end line only; a carried
  `pv` is then a question with these numbers (feedback of 2026-11-30: a small vendored tool is acceptable, compared).

### Measurements (2026-12-01, the host, 8 GiB of zeros into `dd of=/dev/null`)

| Path | Time | Rate | CPU of the program |
|---|---|---|---|
| direct pipe | 2.9–3.0 s | 2.8–2.9 GB/s | 0 |
| relay in Python, 64 KiB | 5.0 s | 1.7 GB/s | 4.6 s (a core) |
| relay in Python, 1 MiB | 13.7–14.9 s | 0.6 GB/s | 13.5–14.1 s |

A backup disk on USB moves 0.1 to 0.4 GB/s, so a relay of 64 KiB would not slow it, at the cost of a sixth to a
quarter of a core and of the program in the path of the data. Reading `/proc` costs nothing on the path.

### Experiment (before the code)

In the VM (Bazzite 44, 2026-12-01): a subvolume of 3 GiB of random data; its stream written by `btrfs send -f` is
3 223 378 243 bytes; the same `btrfs send | btrfs receive`, `rchar` of `btrfs receive` sampled every 0.25 s, rises
with the stream, flat while the receive writes out, and ends at 3 223 343 493: 35 KB, 0.001 % short of the stream.
The receive is found as a descendant of the program named `btrfs` with `receive` among its words, so the one btrbk
starts (through its shell) is found the same way as the program's own. The relay is not needed.

### Consequences

- A share and a time left only for what has a known size; a transfer of unknown size shows bytes and rate.
- No new dependency; no change of the data path.

### Confirmation

`tests/test_transfer.py`: the reading of a /proc of the test's own (only the receives below the process, each at its
highest, one after another adding up), the lines with and without a size, the terminal and the journal, no end line
after a failure, and the fuzz rows of `parse_io` and `parse_stat_ppid` (seeded from the host's /proc).

## Prior art

- **clig.dev** (Robustness, Output): show progress when something takes long; "If `stdout` is not an interactive
  terminal, don't display any animations"; messages to stderr. Taken: the line on a TTY only, on stderr.
- **pv** ([man](https://manpages.debian.org/trixie/pv/pv.1.en.html)): bytes, rate, and an ETA only with a size
  (`-s`); `--watchfd PID` watches another process's open files (their positions; a pipe has none). Taken: the fields
  and the rule on ETA. Not taken as a binary now (not on the images); the fallback names it.
- **btrbk 0.32.7** `--progress`: `mbuffer` in the stream; a pull request adds `--progress-total` from `btrbk diff`
  so that `pv` can show an ETA, and notes that the stream is larger than the diff
  ([#547](https://github.com/digint/btrbk/pull/547)). Not taken: `mbuffer` is not on the images, and no total of an
  incremental stream is known before.
- **zfs send** ([zfs-send(8)](https://manpages.debian.org/testing/zfsutils-linux/zfs-send.8.en.html)): `-v` prints
  progress to stderr, `-n -v` an estimated size; `-V` puts it in the process title, and SIGUSR1 prints it on demand.
  Taken: progress beside the stream on stderr. Not taken: the signal (nobody sends it in a restore).
- **restic** ([manual](https://restic.readthedocs.io/en/latest/manual_rest.html)): on a non-interactive console
  progress is off by default "to not fill your logs"; `RESTIC_PROGRESS_FPS` sets the rate. Taken: no progress lines
  off a terminal, a summary at the end.
- **R's cli package** ([progress](https://cli.r-lib.org/articles/progress-advanced.html)): new lines instead of a
  redrawn one on a non-dynamic terminal, every 3 s. Not taken: the journal gets the end line only.
- **Reading `/proc` of another process**: `pv --watchfd` and the `progress` tool (Xfennec) read the positions of a
  process's files in `/proc`. Taken: the reading beside the process; `rchar` instead of a position, since a pipe has
  none.
