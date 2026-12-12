---
id: ADR-0071
type: decision
status: accepted
decision-makers: [user]
tags: [restore, cli]
revisit-when: a person finds the difference before or after the restore wrong or too long
---

# ADR-0071: The whole difference before and after the restore, and how it is shown

## Context and Problem Statement

Step 4 of M13, where both sides exist: `restore system` computes the difference between the backup and the system
it is restored onto, shows it before the first question and again as a report after the restore, each line under the
rule that explains it or as not explained, never dropped (ADR-0057). The user decided (2026-11-29): the terminal
shows groups with a file of every line; `/etc` compared by sha256, `var` by size and mtime; `home` only in what this
system has and the backup does not, without walking the backup's `home`; the summary by directory after the prior
art of `git diff --dirstat` and dust (ADR-0067). The rest was chosen by the assistant (AFK, 2026-11-29) and accepted by the user on 2026-12-12 ("да", after it was read
through point by point: the rules of `/etc`, the times, the form).

## Decision Outcome

- **Module `compare`** (7.8): the image and the kernel arguments as values, the accounts by name, `/etc` (content,
  mode, owner), `var` (type, size, mtime, target, mode, owner, xattrs; one file system, the pool's mount point left
  out), `home` (only what this system has). A line's group: a rule of E.23, taken from the backup, set aside by the
  exchange, kept by the person's choice, a deletion of the old system kept, or not explained. After the restore,
  taken and set aside become not explained.
- **Two rules of `/etc` added to E.23** with `when`, so that every entry of `/etc` that differs has a rule:
  `the defaults of the image` (the old system did not change it: the new image's version, ADR-0062) and `changed by
  the new system only` (B6 removes nothing). Without them the default files of two images, which differ by the
  hundred (E.20), would be "not explained" in every restore.
- **When.** Before: after the backup is chosen, before phase A (the question about the pool comes earlier: without
  the pool there is no state to keep the file in); once, a later run names the file. After: after phase C, with the
  `config-diff` that B6 kept before it wrote `/etc`.
- **Shown** (`summary`): a row per group with the count and the size; the values of the image, the kernel arguments
  and the accounts under their row; every line not explained, up to 50; the larger groups of `/etc`, `var` and `home`
  folded by directory (`fold`): a budget of 10 rows, the heaviest row opened while it fits, only where its weight
  splits into two children of 3 % or more or along a chain of one directory, never down to its files alone; below 3 %
  one row "… N more". **Written** (`write`): `difference-before.txt` and `.json`, `difference-after.*`, in the progress
  directory.

### Confirmation

`tests/test_compare.py`, `tests/test_restore_after.py::PhaseCTests.test_the_whole_difference_before_once_and_after_phase_c_as_the_report`,
`tests/test_differences.py`.

## Prior art

- `git diff --dirstat`: the share of each directory, a cut-off of 3 % by default, the count of files as one of its
  measures (`files`). Taken: the cut-off and the count where there are no bytes.
- dust: about a terminal's height of rows, the largest entries, found by descending the tree. Taken: the budget of
  rows and opening the heaviest first. Not taken: the bars and the tree drawn with its parents (the rows here are
  flat paths).
- rsync: the quick check (size and mtime) and `--itemize-changes`, one line per path with what differs; `-x` stays on
  one file system. Taken: the comparison of `var`, the attributes of a line, the one file system.
- `rpm -V`: one letter per attribute that differs (digest, size, mode, owner, mtime). Taken: the attributes named
  per line, not one verdict.

## More Information

ADR-0042, ADR-0057, ADR-0062, ADR-0065, ADR-0067, ADR-0070, 7.8, E.20, E.21, E.23, 10.5 step 4.
