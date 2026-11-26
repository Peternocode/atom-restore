---
id: ADR-0035
type: decision
status: rejected
decision-makers: [user]
tags: [development, meta]
---

# ADR-0035: A report of the sections of the spec that no test reads

## Context and Problem Statement

Proposed by the assistant (2026-11-26) to make visible where the link from the prose of the spec to a test is the
assistant's own translation and not a test that reads the spec.

## Decision Outcome

Rejected: without tags in the spec and the tests (as OpenFastTrace has, at a constant cost of marking) such a report
lists nearly the whole spec, most of which is not meant to be read by a machine; it would not touch the real risk, a
wrong translation, which the mutation tests, the user's reading and the list of the assistant's own choices in its
reports address. The column "Read by a test" of the index of the spec already shows which sections a test reads.
