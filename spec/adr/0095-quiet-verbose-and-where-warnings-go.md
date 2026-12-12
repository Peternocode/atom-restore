---
id: ADR-0095
type: decision
status: accepted
decision-makers: [user]
tags: [cli]
revisit-when: someone runs atom-restore from a script of their own
---

# ADR-0095: No `--quiet` yet; `--verbose` as it is; every warning on stderr through one function

## Context and Problem Statement

M16 step 2 (10.8): "`--quiet` and `--verbose`: there are none". Checked 2026-12-01 in the code: `-v/--verbose`
exists (`cli.py`: every external command is logged); `--quiet` does not. And the place of a warning was not one
policy: `capture` and `snapshot` printed theirs to stderr, `send`, `install`, `exclude` and `restore system` to
stdout (nine places), so a warning of `send` was mixed into its output and one of `capture` was not. Section 8
already says "The questions and messages go to stderr, the plan to stdout": the code had drifted from it.

## Decision Outcome

Proposed (2026-12-01, the assistant, M16 step 2); accepted by the user on 2026-12-12 ("да").

- **Every warning on stderr, through `text.warn`** (`warning: …`): one place for the policy, checked by a test that
  no other module prints one.
- **`-v/--verbose` stays as it is**: it adds the external commands, as `rsync -v` and `git -v` add detail; the GNU
  standards ask only that it be spelled `--verbose`.
- **No `--quiet` for now.** Its prior art is for a person who calls a program from a script and wants only errors
  (clig.dev: "to avoid clumsy redirection of `stderr` to `/dev/null`"). atom-restore runs unattended only as its own
  units, whose output is the record in the journal, which a quiet run would empty; the progress of a transfer is
  already off when nobody watches (ADR-0093); a run by hand is read. With a `--quiet` the GNU standards would also
  want `--silent`. Revisit when someone runs it from a script of their own.
- The plan's line "there are none" is corrected in 10.8.

### Consequences

- A script that reads stdout of `send` no longer gets the warnings mixed into it; a person at a terminal sees both
  as before.
- The VM tests read the combined output of a run, so none changes.

### Confirmation

`tests/test_text.py`: `WarnTests` (stderr, the prefix, no other module prints a warning); the tests of `exclude`,
`install`, `send` and `restore system` read their warnings on stderr.

## Prior art

- **clig.dev** (The Basics, Output, Arguments and flags): "Send messaging to `stderr`"; `-q` "to suppress all
  non-essential output", "particularly useful … when running in a script"; `-v` may mean verbose or version. Taken:
  warnings on stderr; `-q` kept for a scripted use that does not exist yet.
- **GNU Coding Standards, the table of long options** ([Option Table](https://www.gnu.org/prep/standards/html_node/Option-Table)):
  `--quiet` and `--silent` as synonyms, to inhibit the usual output; `--verbose` spelled so. Taken for when `-q`
  comes.
- **rsync, git, restic** (`--quiet`): less output, errors always shown; their quiet modes have had bugs where output
  came through anyway (rsync 2007, git push, restic 0.9.4). Noted: a `--quiet` is a policy every print must follow,
  so it is a change across the program, not a flag.
