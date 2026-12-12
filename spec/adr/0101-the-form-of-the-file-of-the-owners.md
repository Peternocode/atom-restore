---
id: ADR-0101
type: decision
status: accepted
decision-makers: [user]
tags: [development, architecture]
revisit-when: a policy that this form cannot hold
---

# ADR-0101: The form of the file of the owners, and what is mutated

## Context and Problem Statement

ADR-0084 decided a file of the owners of the policies read by one test (M18); its form was left to the work.

## Decision Outcome

Chosen by the assistant; accepted by the user on 2026-12-12 ("да").

- `spec/data/policies.json`: policies of three kinds (an import, a reference to a function of the standard library, a
  string), the owners each with why, the exceptions each with its reason and its section or record. A use outside them
  fails, and so does an owner or an exception that no longer uses it.
- The owners of external commands stay in their table of E.10; the file only names which of its commands delete or
  overwrite (`destructive_commands`).
- The mutated modules contain every owner of a delete (a destructive command or a delete of the standard library),
  and also `target`, `restore_system`, `restore_etc`, `restore_accounts`, each with its reason in the file
  (`mutated_besides`). None is left out: the run is made on demand and only reports (E.15), so its cost is time.

### Confirmation

`tests/test_architecture.py::Policies` (a use outside the owners and the exceptions, and an owner or an exception that
no longer uses it, fail); the mutated modules of `tools/measure.py` and `[tool.mutmut]` hold the owners of a delete.

## Prior art

Searched 2026-12-05.

- **ruff `banned-api`** ([TID251](https://docs.astral.sh/ruff/rules/banned-api/)): a banned name with its message.
  Taken: the reason beside the rule. Not: the engine, which frees a file from every banned name at once (ADR-0084).
- **A waiver with its reason on the line** (`noqa`). Not: the reasons are read in one place.

## More Information

10.10; ADR-0084, E.10, E.15; the findings F1 and F2 of the review of M17.
