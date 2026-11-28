---
id: ADR-0078
type: decision
status: proposed
decision-makers: [assistant]
tags: [meta, spec, architecture]
revisit-when: the user answers question 1 of step 3 of M17, or the review of the architecture takes it up
---

# ADR-0078: The forms of the machine-readable parts of the spec, by which side holds the fact

## Context and Problem Statement

Step 3 of M17 asks, for each part of the spec that a test reads as data, who writes and who reads it, its prior art
and the form chosen; the user's first view (2026-11-29, not final) is the data as the source and the view for people
generated from it. Reading the tests found these places
(`spec/changes/m17-inventory-of-prior-art/forms.md`), and they are of three kinds: rules that the code must obey
(the spec holds the fact), copies of a fact that the code holds (two places held equal by a test), and approved
outputs (the bytes of a generated file).

## Decision Outcome

Proposed by the assistant (2026-11-29); nothing is rewritten in M17:

- **A rule for the code** keeps its form, a table of the spec read by a test (FIT): the spec is already the source,
  and generating it from the code would make the decision a view of the code.
- **An approved output** keeps its form (approval testing): the block of the spec is the approved file.
- **A copy of a fact of the code** (the rules of E.23, the synopsis and the exit codes of 8, the mutated modules of
  E.15) is where the user's first view applies: one source, the other generated or a pointer. E.15 becomes a
  pointer to `pyproject.toml` (rule 1 of the spec). For the other three, the form waits for **question 1 of the
  user**: may a table of the spec be generated from the code, with a check that fails when it is stale (cog's
  `--check`)? The spec is the only source of decisions (CLAUDE.md); in a generated table the decision is still read
  in the spec but written in the code. The alternatives: a data file that both read (packed into the program, 4.3),
  or the copy kept as now.

### Consequences

- Good: the user's view is applied where a fact is written twice, and not to the rules, where it would invert the
  spec and the code.
- Bad: question 1 touches the rule of CLAUDE.md, which is the user's; until it is answered three copies stay.

### Confirmation

Pending: the answer of the user, then the items of the plan that rewrite (step 4 of M17).

## Prior art

- **FIT** (searched): tables in a document, connected to the system by fixtures. Taken: the rules stay tables read
  by tests.
- **cog** (searched): the generator inside the document, `--check` in CI. Taken: the form proposed for a copy.
- **Approval testing** (searched): a reviewed approved file. Taken: E.8 and E.22 as they are.
- **doctest** (searched): examples run as tests. Not taken: no part of the spec is an interactive session.
- **OpenAPI** (to check): the description as the source of documentation and clients.

## More Information

ADR-0022, ADR-0073, ADR-0074, ADR-0076, ADR-0077, 4.3, 10.9, CLAUDE.md.
