---
id: ADR-0029
type: decision
status: rejected
decision-makers: [user]
tags: [disk-format]
---

# ADR-0029: A field naming the oldest version that wrote a disk

## Context and Problem Statement

Some formats record the oldest version of the software that wrote to them, so that a reader can tell what to expect.

## Decision Outcome

Not taken: there is one format and one writer so far; the format number of E.2 is enough. Taken up with a second
format.
