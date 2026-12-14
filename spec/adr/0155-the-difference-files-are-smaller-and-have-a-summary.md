---
id: ADR-0155
type: decision
status: accepted
decision-makers: [user]
tags: [restore, blackbox]
revisit-when: a person or a program cannot use a difference file in this form
---

# ADR-0155: The difference files are smaller, have a summary, and are packed in the black box

## Context and Problem Statement

In the restore of 2026-12-14 each difference file was 270 to 290 MB. The text was padded to the longest path, about
400 characters a line; a person cannot open it, and a USB stick took about 40 s for the two.

## Considered Options

1. Pad only the columns before the path (chosen).
2. A file with the summary of the terminal (chosen).
3. Pack the files in the pool and in the black box.
4. Pack only the copy in the black box (chosen).

## Decision Outcome

Options 1, 2 and 4. The text file aligns what, group, change and size; the path, the attributes and the values follow
unpadded. `difference-<when>-summary.txt` holds the summary. In the black box a file of 1 MiB or more is a gzip file
`<name>.gz`, written by `zlib` at level 1. The files of the pool are not packed: they are read in place.

### Consequences

- Good: the text is about half as long; the stick gets a small part of the bytes.
- Bad: a file of the box must be unpacked to be read (file managers and `zgrep` do).

### Confirmation

`tests/test_compare.py`, `tests/test_blackbox.py`. Not measured on a stick; no VM run of its own.

## What it assumes of the system

`zlib` of Python, recorded for every supported system (E.5).

## Prior art

logrotate packs old logs with gzip; `ls`, `column` and dnf pad to the widest cell, which serves a screen, not a file of
hundreds of thousands of lines. Not searched further.
