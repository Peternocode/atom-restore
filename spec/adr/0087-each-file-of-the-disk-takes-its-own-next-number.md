---
id: ADR-0087
type: decision
status: accepted
decision-makers: [user]
tags: [disk-format, program]
amended_by: [ADR-0097]
---

# ADR-0087: The new format of M13 is a number per file; btrbk's names wait

## Context and Problem Statement

Step 8 of M13 records the new format of what M13 changed on the disk (ADR-0059, ADR-0084): the bundle (the files
of M13), `state.json` and `savepoints.json` (the field `format` and sorted keys, F5), and `config.json` (ADR-0083).
Its number was to be decided against ADR-0039, which plans a format 2 of the layout of the disk with its marker.
E.2 already gives each file its own number (the bundle, the marker, the labels, `state.json`). Q32 asks whether
btrbk's names move to `long-iso` in the same format.

## Considered Options

1. A number per file: the bundle 2, `state.json` 2, `savepoints.json` 2; `config.json` stays 1 (new with ADR-0083);
   the marker and the layout unchanged, so format 2 of the layout stays ADR-0039's (M11).
2. One number for the whole disk: everything that changes takes 2, and the layout of ADR-0039 becomes 3.

For Q32: defer it (btrbk keeps `long`), or move to `long-iso` in step 8.

## Decision Outcome

Option 1, proposed by the assistant and accepted by the user (2026-11-29, "По файлам"), and Q32 deferred ("Отложить"):

- Each changed file takes its next number; the readers read 1 and 2. The golden files of what this version writes
  are recorded in `tests/fixtures/disk-format-2/` beside those of format 1 (E.2): the bundle 2, `state.json` 2,
  `savepoints.json` 2, the marker 1.
- btrbk keeps `timestamp_format long`; Q32 stays open, to be taken up after M12 (a name is ambiguous only for a
  snapshot made in the hour the clock changes, and `long-iso` also changes the reference time of btrbk's retention).

### Consequences

- Good: the number of the layout stays where ADR-0039 put it; a reader checks the number of the file it reads.
- Bad: "the disk of format 2" means nothing on its own; the golden directory names what each file is.

### Confirmation

`tests/test_disk_format.py::Writers.test_the_numbers_are_those_of_the_golden_files`,
`tests/test_disk_format.py::Readers.test_the_bundle_is_verified_and_read` (both formats).

## Prior art

- **E.2** of this spec: one number per file since M10 (record).
- **restic**: the repository's `config` and each kind of file have their own version, checked by the reader that
  reads it (from knowledge, to check). Taken: the number belongs to the file.

## More Information

ADR-0034, ADR-0039, ADR-0059, ADR-0084, ADR-0086, E.2, Q32, 10.5.
