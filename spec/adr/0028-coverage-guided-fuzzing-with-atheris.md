---
id: ADR-0028
type: decision
status: proposed
decision-makers: [user]
tags: [development, deferred]
revisit-when: Atheris has a wheel for the Python of the development machine (none for 3.15 on 2026-11-26)
---

# ADR-0028: Coverage-guided fuzzing with Atheris

## Context and Problem Statement

The fuzzer of E.15 has no feedback from coverage. Atheris (libFuzzer for Python) has it, and needs a native build.

## Decision Outcome

To be taken when the condition above is met; until then the fuzzer of E.15 and the structured inputs of ADR-0014.

## Prior art

From the inventory of M17 (2026-11-29).

- Why: generic; how: dependency.
- Atheris.
