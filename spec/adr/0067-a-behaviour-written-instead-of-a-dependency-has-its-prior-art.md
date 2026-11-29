---
id: ADR-0067
type: decision
status: accepted
decision-makers: [user]
tags: [program, cli, meta]
amended_by: ADR-0077
---

# ADR-0067: A behaviour written instead of a dependency has its prior art

## Context and Problem Statement

The program takes no dependency (4.3, ADR-0015), so it writes itself what known tools do. In step 4 of M13 the
assistant proposed a rule for summarising the whole difference by directory ("expand a directory while it holds more
than half of the group") without looking for how others do it; a search found `git diff --dirstat` (a cut-off share,
3% by default) and dust (a budget of lines, the largest entries expanded first), and the rule of the assistant missed
a case both handle (three directories of 30% each). A look over the code (2026-11-29) found more behaviours of the
command line chosen without a model: the format of sizes, the layout of plans, `--json`, the progress of long
operations, `--quiet` and `--verbose`, the text of notifications. The user asked (2026-11-29) whether "written
ourselves, with the models named in the record and a test of their behaviour" can be a rule.

## Decision Outcome

Accepted by the user ("да, записывай и коммить", 2026-11-29), with the name of the section chosen over "Models",
which in this spec already means the model of the restore (ADR-0042) and reads as a data model without the rule:

- A behaviour that the program writes instead of taking a dependency (a summary of a tree, the format of sizes, a
  table, a prompt) has its prior art: its record names the tools or libraries that do the same and what is taken
  from each, in a section `## Prior art`. When none is found, the section says so, so that a behaviour made up from
  nothing is visible as such.
- Its tests check that behaviour: the expected values come from the prior art (a recording of its output on the same
  input, or its documentation), which E.15 already allows (a recording), not only from the code's own idea of it.
- The rule is held by a test for the records tagged `cli` from this one on; the earlier ones are the inventory of
  step 4 of M13 and of a later item of the plan, not rewritten (ADR-0055).

The rule is in the table of zones (4.3), the constraints of the program.

### Confirmation

`tests/test_decisions.py::DecisionLog.test_a_decision_record_names_its_prior_art`,
`tests/test_decisions.py::Helpers.test_prior_art_is_read_up_to_the_next_section_and_asked_of_every_decision_not_rejected`.

## Prior art

- The template of the Rust RFCs has a section "Prior art": how other languages, tools and projects solved the same
  problem, what to take and what to avoid. Taken: the name and the purpose of the section.
- MADR 4.0, the form of these records (ADR-0001), has no such section; "More Information" is the nearest. Taken:
  nothing; the section is added beside it.

## More Information

ADR-0013, ADR-0015, ADR-0042, ADR-0055, 4.3, E.15, 10.5 step 4.
