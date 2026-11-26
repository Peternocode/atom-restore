---
id: ADR-0020
type: decision
status: accepted
decision-makers: [user]
tags: [development, disk-format]
---

# ADR-0020: Inputs that crashed a reader are kept as regression cases

## Context and Problem Statement

A crash found by the fuzzer was fixed and its input lost: the random seed reproduces it only with the same code.

## Decision Outcome

Each input that crashed a reader is kept as a case next to the golden files and read by the tests on every run.

### Confirmation

Pending: step 3 of M10 (10.2) writes the test.
