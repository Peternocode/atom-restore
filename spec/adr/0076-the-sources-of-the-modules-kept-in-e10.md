---
id: ADR-0076
type: decision
status: proposed
decision-makers: [assistant]
tags: [meta, architecture]
revisit-when: the user answers, or step 3 of M17 chooses the form of the machine-readable parts
---

# ADR-0076: The sources of the modules kept in E.10, with a test that fails on an empty one

## Context and Problem Statement

Step 1 of M17 gives each module its two values (ADR-0074) and asks, as the assistant's proposal, where they are kept
and which test fails on an empty one (ADR-0073). Step 3 chooses the form of every machine-readable part of the spec,
so step 1 cannot wait for it without leaving the values unchecked. The user agreed (2026-11-29, "ок" to the
assistant's default for the AFK run) that step 1 keeps them next to the module table of E.10, which `test_architecture`
already reads, as a proposed record that step 3 may move.

## Decision Outcome

Proposed by the assistant (2026-11-29):

- **Where:** a table of E.10, "The source of each module", one row per part: module, why, part, how, source. Why
  is repeated on each row of a module, and the test holds the rows of one module to one value.
- **The form of a source:** `prior art` names its model and what is taken; `own` begins with `searched:` or `needs
  its own:`; `candidate:` names a dependency or model found and not taken (the sign of ADR-0075); `(searched)` marks
  a model found by the search of the step, `(to check)` one named from knowledge.
- **The test** (`test_architecture.SourcesOfModules`): every module has rows and every row is of a module; why is
  `core`, `supporting` or `generic`, and `core` names a D of section 1 or an accepted record decided by the user; how
  is `dependency`, `prior art` or `own`; no part or source is empty; an `own` says what was searched or why it needs
  its own. It checks that the values are there and well formed, not that they are right (ADR-0075, a fitness
  function).

### Consequences

- Good: the values are checked from the first commit of step 1, by the test that already reads E.10.
- Bad: E.10 grows by a table of some eighty rows; and the table is written by hand and read by a test, which is the
  form step 3 is about to question (the data as the source, the view generated, in the user's first view).

### Confirmation

`tests/test_architecture.py::SourcesOfModules`.

## Prior art

- **FIT and Concordion** (to check, step 3): a table in a document that a test runs. Taken: the table of E.10 is read by the test
  (as the module table and the owners already are). To be weighed against the other forms in step 3.
- **Fitness functions** (ADR-0075): taken: a check of presence and form, not of judgement.

## More Information

ADR-0067, ADR-0073, ADR-0074, ADR-0075, E.10, 10.9.
