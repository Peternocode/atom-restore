---
id: ADR-0125
type: decision
status: accepted
decision-makers: [user]
tags: [tests, spec, restore]
amends: ADR-0120
revisit-when: the list holds a row nobody reads
---

# ADR-0125: What the doubles cannot show is a list in the spec, and a test checks that its VM tests exist

## Context and Problem Statement

Item 4 of ADR-0120 keeps, beside the graph, a list of what only the VM or the host can show (a closed terminal, a
failing boot, the terminal at the login, no network, a second terminal, a power cut between two writes of Python, one
kill in the copy of B7), each row with the VM test that covers it or "none yet". The user asked (2026-12-12) by what
rules the graph and what goes with it are kept current. The list is the one part with no rule: it lies in an accepted
record, which is sealed by git (ADR-0055), so it can be amended only by a new record, and its Confirmation says
"checked by reading".

## Decision Outcome

Decided by the user on 2026-12-12 ("да"): the table in E.20, the test of the names of the VM tests, the count in the
report. The wording is the assistant's.

1. **The list is a table of the spec**, in E.20 (VM scenarios): a row, what it is about, the VM test that covers it
   (`vmtests/test_x.py::Class`) or `none yet`, and the date of the last row change. The seven rows of ADR-0120 are its
   first content; ADR-0120 item 4 then says "see E.20" and nothing else (a decision, one place).
2. **A test of the spec checks it** (`tests/test_spec.py`): each named VM test exists, as `test_decisions` checks the
   tests an accepted record names; a row with `none yet` is allowed and counted, and the count is printed by
   `tools/plan.py report` so that a gap is seen, not hidden.
3. **A row is added** when a sweep, a review or a real run finds what the doubles cannot show; **a row is removed
   or its test named** when a VM test covers it. The finder writes the row in the same commit, as a record is written
   with its decision.

### Consequences

- Good: the list is edited like the rest of the spec, checked, and visible in the plan report.
- Bad: one more table to keep; "none yet" rows can stay for long (the count shows it, nothing forces it).

### Confirmation

`tests/test_gaps.py` (the form of the table, and each VM test it names exists), `tools/gaps.py report` and the line of
`tools/plan.py report` and `brief` (the count). Done on 2026-12-12; the table is in E.20.

## Prior art

- Why: supporting; how: prior art.
- Searched 2026-12-12, before the code: pytest `xfail(strict=True)`
  ([docs](https://docs.pytest.org/skipping.html)): a known failure that fails the run when it unexpectedly passes
  (the `FOUND` of the failure sweep does the same). Chromium and WebKit keep known failures in expectation files,
  with a bug link (WebKit's linter complains without one), and move the entries whose bugs have been still for three
  months to a separate file
  ([StaleTestExpectations](https://chromium.googlesource.com/chromium/src/+/HEAD/third_party/blink/web_tests/StaleTestExpectations));
  scripts remove an expectation that passes. Traceability matrices of requirements to tests
  ([NASA](https://swehb.nasa.gov/x/agH7)) list what is not tested. Taken: a list beside the tests with a reason
  and a date, and a check that what it names is there. Not taken: the removal of a row by a script (a row is
  removed by the person who covers it); a bug link (the column "What it is" names the Q or ADR). Not found: a source
  for the check that the named test exists; it is the same as the one of `test_decisions`.

## More Information

ADR-0055 (sealed records), ADR-0067, ADR-0120 (item 4); E.20; `tests/test_spec.py`, `tools/plan.py`.
