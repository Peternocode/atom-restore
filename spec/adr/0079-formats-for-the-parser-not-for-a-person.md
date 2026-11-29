---
id: ADR-0079
type: decision
status: accepted
decision-makers: [user]
tags: [meta, spec, architecture, program]
supersedes: ADR-0078
---

# ADR-0079: The project's own data is written for the parser, not for a person

## Context and Problem Statement

M17 step 1 kept the sources of the modules as a Markdown table of E.10 because two tables there were already read by
tests, and ADR-0078 kept every rule for the code in that form; the assistant then proposed TOML as "convenient for a
person". The user answered (2026-11-29) that they do not read such technical files, at most for a diagnosis when the
assistant cannot find a fault: "форматы ВСЕГО кроме непосредственного вывода CLI могут быть записаны не в «удобной
форме», а в той которую удобнее парсить. Век ручного редактирования конфигов уходит." A Markdown table read by a
regular expression is one of the worst forms to parse: no parser, no types, a `|` in a cell or a wrapped row drops a
row without a failure.

## Decision Outcome

Accepted by the user ("ок", 2026-11-29, to the assistant's reading of the rule with its exceptions):

- **The data the project writes for itself** (the spec's tables that tests read, the inventory of M17, data the
  program keeps) is **JSON**: written with an indent and sorted keys, so that a change is a diff of its own lines;
  a reason is a field, not a comment. JSON is in the standard library from Python 3.9 (D8; `tomllib` only from 3.11),
  and the readers and the fuzzer already handle it (E.10, ADR-0011). No Markdown view of it is made for people.
- **Exceptions**, where a person reads: the output of the command line (section 8); the texts for a person outside it
  (the README of the disk, E.22; the notifications, E.13); the formats on the backup disk stay text that a person can
  open without the tool (4.3), which JSON is. Formats that other tools own (`btrbk.conf`, units, fstab, udev) are
  theirs.
- **Open:** `config.toml`, the person's file today (E.10, `config_edit`): whether it becomes an inner format changed
  only by commands is a question of the vision (Q31).
- It replaces ADR-0078: a rule for the code and a copy of a fact of the code are both data; which side holds the
  fact decides who writes the file, not its format. The places of step 3 of M17 are rewritten by it after the review
  of the architecture (`spec/changes/m17-inventory-of-prior-art/forms.md`).

### Consequences

- Good: the data is read by a parser with types; a broken file fails at once, not by a row lost to a regular
  expression.
- Bad: JSON costs more tokens than a table (the keys repeat), which matters only for the files of the mandatory read.

### Confirmation

`tests/test_architecture.py::SourcesOfModules.test_the_file_is_written_as_the_rule_of_formats_says` (the first file
of the rule); the other places follow as items of the plan.

## Prior art

- The tools of the image give JSON for machines beside their text for people: `lsblk -J`, `findmnt -J`,
  `rpm-ostree status --json` (read by `parsers`). Taken: JSON as the form for a reader that is a program.
- Linguist's `languages.yml`, OpenAPI: the data as the source (step 3 of M17). Taken: the data is the source; not
  taken: the generated documents.

## More Information

ADR-0011, ADR-0076, ADR-0078, 4.3, D8, E.10, Q31, 10.9.
