---
id: ADR-0105
type: decision
status: accepted
decision-makers: [user]
tags: [program, architecture, restore, vision]
amends: []
---

# ADR-0105: The program checks the result of what it does, and does not work around the defects of others' code

## Context and Problem Statement

In step 2 of M15 the assistant proposed first a rollback script of the program and then a directory made for a bug of
bootc (ADR-0102, ADR-0103). The user: the program is not to patch what is outside its responsibility. The spec had
only the non-goal of rolling back the image (2.2), no general rule. btrbk is not the program's code either, though
`install` and `send` carry it.

## Considered Options

1. No rule; each case judged when it comes.
2. "The program does not work around errors of the system; it protects only against the consequences of its own
   actions": the first wording, not taken (the user: strange).
3. The two known principles, end-to-end and upstream first (chosen).

## Decision Outcome

Option 3, accepted by the user ("да", 2026-12-05): the program answers for the result of what it does and checks it
itself (end-to-end). Others' code, the system's and what the program carries, it does not change, and it does not
work around its defects: they are reported to the project they come from (upstream first). In 2.1.

### Consequences

- Good: the program stays small; a protection is against a class of failure, not a copy of a fix.
- Bad: until upstream fixes a defect the person may have to act by hand; the program only says so.

### Confirmation

No check: a rule for design and review.

## Prior art

- Why: core; how: prior art.
- Saltzer, Reed, Clark, [End-to-End Arguments in System Design](https://web.mit.edu/Saltzer/www/publications/endtoend/endtoend.pdf):
  a function is done completely only with the knowledge at the end points. Taken: the program checks the outcome; the
  lower mechanisms help. The transfer to a restore is our reading.
- Fedora, [Staying Close to Upstream Projects](https://docs.fedoraproject.org/ms/package-maintainers/Staying_Close_to_Upstream_Projects/).
  Taken: a defect is fixed where it is. Not: its exception for an unresponsive upstream.

## More Information

2.1, 2.2; ADR-0066, ADR-0103, ADR-0104.
