---
id: ADR-0015
type: decision
status: accepted
decision-makers: [user]
tags: [program, zones]
---

# ADR-0015: The program may take a pure-Python dependency packed into its file

## Context and Problem Statement

2.1 and section 8 say "standard library only". What that protects is that the one file runs from the backup disk
on a fresh system, with no network, nothing layered on the image and Python 3.9 for the portable part (D8). A
dependency packed into the zipapp keeps all of that.

## Decision Outcome

A dependency of the program is allowed when it is pure Python, packed into the file by `tools/build.py`, supports
Python 3.9, and the gain is named in its own record. None is taken now; the test of the imports stays as it is
until one is.

### Confirmation

`tests/test_architecture.py` checks that every import is the standard library or the package; a dependency taken
under this rule changes that test in the same commit as its record.

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: supporting; how: prior art.
- Vendoring into a zipapp, as pip's `_vendor` and shiv or pex (to check).
