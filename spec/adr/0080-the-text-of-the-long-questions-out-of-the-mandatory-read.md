---
id: ADR-0080
type: decision
status: accepted
decision-makers: [user]
tags: [spec, meta]
amended_by: [ADR-0081]
---

# ADR-0080: The text of the long open questions out of the mandatory read

## Context and Problem Statement

The mandatory read (`spec/README.md`, `00-core.md`, `10-plan.md`) had reached 49 642 of its 50 000 bytes (ADR-0045).
Section 11 took 11 763 of them, of which about 8 KB were the full texts of nine open questions (Q2, Q15, Q21, Q23,
Q25, Q27 to Q30), needed only by a session that works on one of them. The user asked why the read runs into its
limit and what to do; of the assistant's two proposals (the texts of the questions out, the rows of the finished
milestones shortened) the user chose the first ("только 1", 2026-11-29). The limit stays.

## Decision Outcome

- The full text of a long open question is in `spec/data/questions.json` (JSON, ADR-0079); section 11 keeps one row
  per question: its number, a title and what closes it, and says where the text is. A short question stays whole in
  its row.
- The rows of the closed questions stay in section 11 as one line each: the code names them (`Q22`), and
  `test_spec` finds a section the code names only among the rows of the spec. Their full text is already in
  `history/plan.md` (ADR-0046).
- The prose of `spec/data/` is checked as the spec's is: an `ADR-NNNN` it names exists (`test_decisions`), a
  `module.name` it names is defined (`test_spec`).

### Consequences

- Good: the mandatory read falls to about 41 KB, with room under the limit.
- Bad: a session that works on an open question reads one more file, which the row of section 11 points to.

### Confirmation

`tests/test_spec.py::MandatoryRead.test_the_files_read_at_the_start_of_every_session_stay_within_their_budget`,
`tests/test_decisions.py::DecisionLog.test_every_adr_reference_resolves`.

## Prior art

- ADR-0046 (H2): the chronicles and the closed questions moved to `history/plan.md`, out of the mandatory read.
  Taken: the same move for the long texts of the open questions.

## More Information

ADR-0045, ADR-0046, ADR-0079, 11.
