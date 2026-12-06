---
id: ADR-0113
type: decision
status: accepted
decision-makers: [user]
tags: [meta, program, vision]
amends: [ADR-0001]
---

# ADR-0113: What a decision assumes of the system is written down and checked

## Context and Problem Statement

On 2026-12-05 six claims about the system were found wrong in the program or its tests: `/usr/local` is readable when
systemd reads its units (it is below `/var`); the system is idle when `rpm-ostree` has no transaction (`bootc` pulls
the image, and the one thing they share is a lock); a mask in `/run` overrides a unit in `/etc` (it does not); the
rollback of greenboot works (it needs a directory a fresh system lacks, ADR-0102); the labels are as the policy says
(Bazzite 45 itself breaks it in two places); enabled means running. Each was an assumption in code, spec or test
that nobody had checked on the system at the place that mattered. E.5 does it for commands, modules and languages;
nothing did for places, orders and who else acts.

## Considered Options

1. Nothing new.
2. A list of facts of the system as data, each with its check and the decisions that rest on it.
3. Two questions in each record of a decision, and the claim written with how it was checked (chosen).

## Decision Outcome

Option 3, proposed by the assistant and accepted by the user ("да", 2026-12-05). A fact list (option 2) was weighed
and left: it catches no assumption that nobody thought of, it only shows that a fact checked on one system was not
checked on another, and that is also shown by running the VM tests on every recorded system before a run like M12.
It is open again if the class recurs.

- What a decision assumes of the system is written in its record, each claim with how it was checked on a recorded
  system, or that it was not.
- Two questions come first: what else on this system acts on the same resource, and when is the resource available.
- The record carries them in a section `## What it assumes of the system`; the form of ADR-0001 is amended so.

### Consequences

- Good: the two questions would have found the two most costly cases of the day before any code.
- Bad: nothing checks that they were asked; it rests on who writes the record.

### Confirmation

No check: a rule for design and review (CLAUDE.md names it).

## Prior art

- Why: core; how: own.
- E.5 and ADR-0092: the needs of the program are derived and checked against each recorded system. Taken: the idea,
  for commands and modules only; this record extends the habit to claims by words.
- End-to-end (ADR-0105): the program checks the result. This is the same turned to what the program takes as given.
- No outside source for the wording was searched.

## More Information

ADR-0001, ADR-0092, ADR-0102, ADR-0109, ADR-0110, ADR-0112.
