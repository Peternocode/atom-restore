---
id: ADR-0134
type: decision
status: proposed
decision-makers: [assistant]
tags: [cli, questions, ui]
revisit-when: a person reads the line `[y/n]` and still does not know what Enter does; or a command is run in a script that answers by an empty line
---

# ADR-0134: A yes/no question shows `[y/n]` and has no default

## Context and Problem Statement

Q44 (2026-12-09, the user, after the real restore): the case of the letter in `[y/N]` and `[Y/n]` is not read as "the
default"; more words in the line are one more string on a crowded screen. ADR-0132 cut the questions to one `Apply?` and
a few choices; what is left is the shape of those lines.

## Decision Outcome

Proposed by the assistant (the user's Q44 note asks for a line that needs no reading of letter case):

1. Every yes/no question of the program (`ui.yes_no`) ends with `[y/n]`. There is no default: an empty line asks again,
   `y`/`yes` and `n`/`no` answer, the end of input and a missing terminal still mean no (section 8: nothing is assumed).
2. The cost is one key more than Enter; for a question that starts a long, writing run that is the point.
3. The template of choices (`Take these? [Y/n]`, section 8) is not changed here: after ADR-0132 it is printed, not asked.

### Consequences

- Good: no line depends on the case of a letter; a person cannot start a write by a stray Enter.
- Bad: a script that answers by empty lines now loops until the end of input and then answers no; every such use has
  `--yes` or a flag (section 8), checked by the unit tests.

### Confirmation

`tests/test_ui.py` (an empty line asks again; no terminal is no), the unit tests that answer the questions, and the VM
tests that answer by text (ADR-0114; the text of a question is matched without its `[y/n]`).

## What it assumes of the system

Nothing beyond a terminal that sends a line. Not checked on a system other than the VM images.

## Prior art

- **ssh** asks `Are you sure you want to continue connecting (yes/no)?` and accepts only a typed answer, no default:
  the shape for a step that is costly to undo.
- **git** (`git clean -i`, `git add -p`) asks `[y,n,...]` with no default.
- **apt, dnf, pacman** use `[Y/n]`: Enter accepts; the case of the letter carries the default, which is what Q44 says
  is not understood.
- The convention in prompt libraries is the capital letter for the default, and `[y/N]` for destructive steps
  (search of 2026-12-13: library docs and blog posts; the page of clig.dev was not among the results).

Taken: the ssh and git shape (explicit answer), with the short forms `y` and `n`. Not taken: the full word `yes` as the
only answer (ssh), which the short forms of the VM tests and the people of this project do not need.
