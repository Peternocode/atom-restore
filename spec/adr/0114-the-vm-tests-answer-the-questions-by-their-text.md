---
id: ADR-0114
type: decision
status: accepted
decision-makers: [user]
tags: [testing, vm]
revisit-when: the user reads it; or the next change of a question of `restore system` that breaks a VM test by a shift of answers
---

# ADR-0114: The VM tests answer the questions of the program by their text, not by their order

## Context and Problem Statement

`scenario.on_terminal` types a list of answers (`y`, `y`, `n`) in order. When M15 added the question of A0, `test_full` and
`test_other_machine` went on answering the old list: every answer moved one question on, and the test failed far from the cause
("Reboot now" not found), found only at the run on Bazzite 45 on 2026-12-06. The order of the answers and the order of the
questions are two places that must be kept equal by hand.

## Considered Options

1. Keep the list of answers in order (now).
2. Pairs of a text of the question and the answer; a question with no pair, or a pair never used, fails the test (proposed).
3. The program publishes its questions as data, and the tests build the answers from them.

## Decision Outcome

Option 2, proposed: `on_terminal(v, command, answers)` takes pairs `(text, answer)`; the answer is typed when the text is in the
output, in the order the questions come; an unexpected question stops the test and names its text; a pair left unused is reported
at the end. Option 3 would put the needs of the tests into the program and still cannot tell `Do this?` of the pool from
`Do this?` of phase A without the text of the step.

### Consequences

- Good: a new question fails at once with its own text, in the test of the step that asks it.
- Bad: the texts of the questions are now in the tests, and a reworded question breaks them (loudly, with the new text); 14 calls in
  6 tests change.

### Confirmation

`tests/test_scenario.py::Terminal`; the VM tests that call `scenario.on_terminal` with pairs.

## What it assumes of the system

- The questions are written to the terminal before the program reads the answer: checked in `vmtests/scenario.py` (`PTY`
  runs the program on a pseudo-terminal) only by use, not by an experiment of its own.
- A `printf` of all the answers fed into the pseudo-terminal at once is what is done now; reading the output as it comes needs a
  loop on the terminal (e.g. `pexpect`, which the VM has not: not checked), or the same loop in the helper `PTY`.

## Prior art

- Why: core; how: prior art.
- Expect (`expect(1)`, [pattern-action pairs](https://www.oreilly.com/library/view/exploring-expect/9781565920903/ch03s05.html)):
  a list of patterns with an action each; the first match in the output wins. Taken: pairs of text and answer. Not taken: the
  order is not fixed in a script, here it is, to tell a repeated question.
- pexpect ([`expect` with a list of patterns, `TIMEOUT`, `EOF`](https://pexpect.readthedocs.io/en/stable/api/pexpect.html)):
  without a fallback a non-matching prompt ends in an exception; with `TIMEOUT` and `EOF` in the list the test can report the
  output. Taken: the fallback, so that a test names the unexpected question. `expect_exact` for plain text, as `[y/N]` has regex
  characters.
- Ansible `expect` ([`responses`](https://docs.ansible.com/projects/ansible/latest/collections/ansible/builtin/expect_module.html)):
  a regex per question, a list of answers for a question asked more than once, and the default 30 s timeout. Taken: a list of
  answers for a repeated question (`Do this?`). Its own pitfall (a loose pattern answers anything) is why the texts are exact.
- Not searched: how projects of the same kind (bootc, rpm-ostree) test their prompts.

## More Information

ADR-0067; E.15; `vmtests/scenario.py`.
