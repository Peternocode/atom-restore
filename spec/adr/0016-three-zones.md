---
id: ADR-0016
type: decision
status: accepted
decision-makers: [user]
tags: [zones, meta]
---

# ADR-0016: Three zones with their own rules: the program, development, the disk formats

## Context and Problem Statement

A rule of the program had leaked into development (ADR-0013), and the formats on the backup disk had no rule of
their own although they outlive every version of the code. The practice reviewed on 2026-11-26 (supply-chain
levels, the split of a product from its build tools, versioned file formats) separates such zones.

## Decision Outcome

Section 4 names three zones and, by reference, the aim, the constraints and the checks of each: the delivered
program (one file, standard library, Python 3.9 for the portable part); development (the best tool in the virtual
environment, ADR-0013); the formats on the backup disk (a format number, golden files, fuzzed readers; step 3).

### Confirmation

No check: a table (4.3) that names the checks of each zone; those of the formats on the disk are ADR-0011, ADR-0012
and ADR-0020, and of the program `tests/test_architecture.py`.

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: supporting; how: own (needs its own).
- The aims of this project (4.3).
