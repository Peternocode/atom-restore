---
id: ADR-0076
type: decision
status: accepted
decision-makers: [user]
tags: [meta, architecture]
---

# ADR-0076: The sources of the modules kept in one file of data, with a test that fails on an empty one

## Context and Problem Statement

Step 1 of M17 gives each module its two values (ADR-0074) and asks, as the assistant's proposal, where they are kept
and which test fails on an empty one (ADR-0073). The first form was a Markdown table of E.10 beside the module
table, chosen because the tests already read tables there; the user asked why a table and not JSON, and decided
that the project's own data is written for the parser (ADR-0079).

## Decision Outcome

Accepted by the user ("ок", 2026-11-29, to the assistant's plan after ADR-0079):

- **Where:** `spec/data/sources.json`; E.10 names it and says what it holds. One entry per module: `why`, the
  `decisions` of the user a `core` module carries, and its `parts`, each with `part`, `how`, `source`, for an `own`
  part `own` (`searched` or `needs its own`), and `candidate` where a dependency or model was found and not taken
  (the sign of ADR-0075). In a source, `(searched)`, `(record)` and `(to check)` say how its model was found.
- **The test** (`test_architecture.SourcesOfModules`): every module has an entry and every entry is of a module;
  `why` and `how` are of their lists; `core` names a D of section 1 or an accepted record decided by the user, and
  only `core` names decisions; no part or source is empty; an `own` part says whether it was searched or why it
  needs its own; the file is written as ADR-0079 says. It checks that the values are there and well formed, not
  that they are right (ADR-0075, a fitness function).

### Consequences

- Good: the values are read by a parser and checked from the first commit of step 1.
- Bad: a model's state (`(searched)`, `(to check)`) stays inside the text of a source, since one source often names
  several models.

### Confirmation

`tests/test_architecture.py::SourcesOfModules.test_every_module_has_its_source`.

## Prior art

- **Fitness functions** (ADR-0075): taken: a check of presence and form, not of judgement.
- **FIT** (step 3 of M17): a table of a document read by a test. Taken first, then left for JSON (ADR-0079).

## More Information

ADR-0067, ADR-0073, ADR-0074, ADR-0075, ADR-0079, E.10, 10.9.
