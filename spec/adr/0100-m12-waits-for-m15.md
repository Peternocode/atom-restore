---
id: ADR-0100
type: decision
status: accepted
decision-makers: [user]
tags: [planning, restore, data-safety]
---

# ADR-0100: The real restore of the working machine waits for the check and the way back

## Context and Problem Statement

10.7 left to the user whether M12, a real restore of the working machine, waits for M15, which checks the result of a
restore and undoes it when the system does not boot or work (ADR-0066).

## Decision Outcome

It waits (the user, 2026-12-05: "M12 ждёт M15").

### Confirmation

`tests/test_plan.py::Form.test_the_plan_of_the_project_has_no_error` (the link of M12 is read); the order itself is
`after` of M12 in `spec/10-plan.md`.

## Prior art

Not searched: an order of two milestones, no new behaviour.

## More Information

10.4, 10.7; ADR-0066, ADR-0099.
