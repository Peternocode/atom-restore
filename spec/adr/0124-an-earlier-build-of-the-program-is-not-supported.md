---
id: ADR-0124
type: decision
status: accepted
decision-makers: [user]
tags: [meta, spec]
revisit-when: the first backup disk or system that matters carries what a build wrote
---

# ADR-0124: What an earlier build of the program wrote or did is not supported

## Context and Problem Statement

The assistant proposed again and again to keep working with a solution the project had left (a form of a record, a
name, a behaviour), and the user had to say each time that it is not wanted. The spec had two cases of a clean break
(the renaming of the program, ADR-0096; the `format` of `config.json`, refused when it is not 1, no migration) and no
rule (searched 2026-12-12 in `spec/`, `spec/notes/`, `CLAUDE.md` and the records for backward, compatib, legacy,
migrat).

## Decision Outcome

Decided by the user on 2026-12-12 ("да"). The program is in development and is not a product yet: while no system and
no backup disk that matters carries what an earlier build wrote, what the spec replaced is **not read, not migrated
and not kept** (formats, names, behaviour, flags). It is written once, in section 2.2 of the spec. What is not
recognised is refused with a line, not guessed (ADR-0123; `format` of `config.json`). The user names an exception
where one is wanted. The rule ends with the first backup disk or system that matters; a record then says what
is kept.

### Consequences

- Good: a decision changes the code once, with no reading of the old form; the assistant does not propose it.
- Bad: a state or a disk made by an earlier build may be refused, and a restore in progress across an update of the
  program is started again.

### Confirmation

No check: a rule for the assistant and for the review; the two cases it generalises are checked by their tests.

## Prior art

- Why: supporting; how: prior art.
- **Semantic Versioning 2.0.0**, item 4: "Major version zero (0.y.z) is for initial development. Anything MAY change at
  any time. The public API SHOULD NOT be considered stable." (the spec already follows its item 8, E.11). Taken: the
  stage, and the end of it at the first thing that matters. Not taken: version numbers for the formats.

## More Information

ADR-0083, ADR-0096, ADR-0123; section 2.2; `CLAUDE.md`.
