---
id: ADR-0068
type: decision
status: accepted
decision-makers: [user]
tags: [cli, scope]
---

# ADR-0068: The output of the command line checked against practice, in step 4 of M13 and in M16

## Context and Problem Statement

A look over the code (2026-11-29, after ADR-0067) found six behaviours of the output chosen without a model: the format
of sizes, the layout of plans, `--json`, the progress of long operations, `--quiet` and `--verbose`, the text of the
notifications. The first three are what step 4 of M13 shows anyway; the other three are not part of it. M12 is the first
real use by a person, where a silent `receive` of tens of GB matters.

## Decision Outcome

Accepted by the user ("да, записывай оба и коммить", 2026-11-29), as the assistant proposed:

- The format of sizes, the layout of plans and `--json` are part of step 4 of M13
  (`spec/changes/m13-list-of-differences/tasks.md`): one form for each, checked against its prior art.
- The progress of long operations, `--quiet` and `--verbose`, and the text of the notifications are a milestone of
  their own, M16 (10, 10.8), before M12; M12 waits for it.

### Confirmation

Pending: step 4 of M13 and the steps of M16 (10.8), each with its record (ADR-0067).

## Prior art

None for this record itself: it decides where the work goes. The sources to check each behaviour against are named in
the records of 10.8 and of step 4 (clig.dev, the GNU standards and their tools, the installers).

## More Information

ADR-0041, ADR-0067, 10, 10.5 step 4, 10.8, E.13.
