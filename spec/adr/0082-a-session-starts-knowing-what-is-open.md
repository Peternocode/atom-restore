---
id: ADR-0082
type: decision
status: accepted
decision-makers: [user]
tags: [meta, development]
---

# ADR-0082: A session starts knowing what is open, by number

## Context and Problem Statement

After ADR-0081 section 11 is a pointer, so a session no longer sees at its start which questions are open; the
assistant had relied on the mandatory read for it, and nothing ran by itself: `tools/decisions.py report` is run
when remembered. The user asked whether an agent hook does it (2026-11-29); none existed. The assistant proposed a
hook that prints a line per question with its title and what closes it; the user answered that at the start only
the status matters ("Зачем строки если агенту в начале сессии важен только статус вопроса - закрыт или нет?"), and
then "да".

## Decision Outcome

- `tools/decisions.py brief` prints two lines: the open questions of `spec/data/questions.json` and the records
  still `proposed`, by number, each with the file where the details are.
- The hook `SessionStart` of the project (`.claude/settings.json`) runs it; its output enters the context of every
  session.
- A question or a record that a task touches is read in its file then. A task that touches a question without the
  spec naming it there is a missing reference, fixed in the spec, not by more text at the start.

### Consequences

- Good: two lines instead of section 11, and always present, not remembered.
- Bad: the hook is of Claude Code; another agent reads the line in no way but by running the command.

### Confirmation

`tests/test_decisions.py::Helpers.test_the_brief_names_only_what_is_open_by_number`.

## Prior art

- The hooks of Claude Code: the output of a `SessionStart` command is added to the context of the session. Taken
  whole.
- `git status` at the start of work: what is pending, briefly. Taken: the numbers only.

## More Information

ADR-0045, ADR-0080, ADR-0081, 11.
