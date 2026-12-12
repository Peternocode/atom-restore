---
id: ADR-0069
type: decision
status: accepted
decision-makers: [user]
tags: [program, cli]
revisit-when: a size or a table is printed in a way that is not these two
---

# ADR-0069: One format of sizes and one way of aligning columns

## Context and Problem Statement

Step 4 of M13 shows sizes and tables, and the program had five ways of writing a size (`ui.human_size`, which showed
300 MiB as "0.3 GiB"; `savepoint.amount`, made after 144 KiB was shown as "0.0 GiB", E.18; and `%.1f GiB` or
`%d MiB` written by hand in `check`, `disk`, `exclude` and `install`) and seven tables aligned by fixed widths
(`%-46s`, `%-60s`, …), which cut nothing but pad to a width chosen once. ADR-0068 put both into step 4.

## Decision Outcome

Chosen by the assistant while working on step 4 of M13 (AFK, 2026-11-29); accepted by the user on 2026-12-12 ("да"):

- **One format of sizes**, `text.human_size`: powers of 1024 with the IEC names (`B`, `KiB`, `MiB`, `GiB`, `TiB`),
  in the largest unit where the value is at least 1; one decimal below 10, none from 10 on; rounded to the nearest.
  Every size the program prints goes through it; a limit of the configuration keeps its own unit (`the limit is
  30 GiB`, from `min_free_target_gib`).
- **One way of aligning a table**, `text.columns`: widths from the content, two spaces between columns, sizes and
  counts aligned to the right, the last column not padded.
- A new module `text` in the core and in the portable group (E.10), since `list` prints a table and runs on any
  Linux (D8).
- The phrase that `disk enroll` asks to be typed follows the format: `932 GiB WDC WD10EZEX-00` where it was
  `931.5 GiB …` (E.14).

### Confirmation

`tests/test_text.py`; the tests of the commands that print sizes and tables (`tests/test_disk.py`,
`tests/test_status.py`, `tests/test_savepoint.py`, `tests/test_check.py`, `tests/test_exclude.py`).

## Prior art

- GNU coreutils, `-h` of `du`, `df` and `ls` (`human_readable` of gnulib): powers of 1024, one decimal below 10 and
  none from 10 on. Taken: the scale and the precision. Not taken: the one-letter suffix (`G`, which `--si` also uses
  for powers of 1000, and this spec and the configuration say `GiB`) and the rounding up (a free space shown would
  be above the real one, next to a limit).
- IEC 80000-13 and Python's `humanize.naturalsize(binary=True)` ("1.5 GiB"): the names of the units with a space
  before them. Taken: the names; its fixed one decimal (`"300.0 MiB"`) is not.
- `column -t` of util-linux: columns as wide as their content. dnf, the table of a transaction: the sizes aligned to
  the right. Taken: both.

## More Information

ADR-0067, ADR-0068, E.10, E.14, E.18, 10.5 step 4.
