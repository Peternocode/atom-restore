---
id: ADR-0007
type: decision
status: accepted
decision-makers: [user]
tags: [program, scope]
---

# ADR-0007: The word bazzite appears only where it means something

## Context and Problem Statement

With the Fedora Atomic Desktops as a secondary goal (ADR-0004), a rule fitted to Bazzite in the code is a cost to
find later. The rule of E.10 ("ask the target, list only meaning") says where such knowledge may be.

## Decision Outcome

A test fails when `bazzite` appears in the source outside the tables of meaning, the prefix of the disk (ADR-0003)
and the listed texts for the person.

### Confirmation

Pending: step 4 of M10 (10.2) writes the test.
