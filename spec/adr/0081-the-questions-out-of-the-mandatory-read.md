---
id: ADR-0081
type: decision
status: accepted
decision-makers: [user]
tags: [spec, meta]
amends: ADR-0080
---

# ADR-0081: The questions, all of them, out of the mandatory read

## Context and Problem Statement

ADR-0080 moved the full text of the long open questions to `spec/data/questions.json` and kept in section 11 a row
per question, the short ones whole. The user asked whether that is a principle (2026-11-29: "Короткие Q6, Q9, Q10 и
Q31 и так умещаются в строку. Такой принцип? Может что-то одно - вопросы не в обязательном чтении?"). It was not:
the split by length was a convenience, and it put one kind of data in two places, where a question was looked for
by the length of its text.

## Decision Outcome

Taken as the user put it:

- Every question, open or closed, is an entry of `spec/data/questions.json`: `id`, `status` (`open`, `closed`,
  `moot`, `decided`), `title`, `closed_by` and, for a long open one, `text`. A list in the order of the numbers,
  since sorted keys (ADR-0079) would put Q10 before Q2.
- Section 11 keeps its heading (section numbers are stable) and one paragraph pointing to the file. The full text of
  a closed question stays in `history/plan.md`.
- `test_spec` takes the numbers of the questions from the file, so a `Q22` in the code still has to exist.

### Consequences

- Good: one place for the questions; the mandatory read loses the rows of section 11 too.
- Bad: what is open is no longer seen at the start of a session; a row of a milestone names a question it waits
  for (M17: Q31).

### Confirmation

`tests/test_spec.py::References.test_every_section_the_code_names_exists_in_the_spec`,
`tests/test_spec.py::MandatoryRead.test_the_files_read_at_the_start_of_every_session_stay_within_their_budget`.

## Prior art

- ADR-0046 and ADR-0080: what a session does not need at its start goes behind a pointer. Taken whole.

## More Information

ADR-0045, ADR-0046, ADR-0079, ADR-0080, 11.
