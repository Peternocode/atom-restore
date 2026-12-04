---
id: ADR-0084
type: decision
status: accepted
decision-makers: [user]
tags: [program, architecture, disk-format, development]
amends: ADR-0059
---

# ADR-0084: The rewrites of the review of M17: the formats in the new format of M13, the policies in M18

## Context and Problem Statement

The review of M17 (`spec/changes/m17-inventory-of-prior-art/review.md`) found six findings, F1 to F6, and a gap of
ADR-0083: the configuration on the disk is part of the layout of 4.2, a format "read later by a newer version" (4.3),
and ADR-0083 refuses a disk without `config.json`. M17 only reads and records (10, its row); the rewrites need a
place in the plan. Three of them change what is on the disk (F3, the names of the files of the bundle; F5, the field
of the version and the options of the serialization; ADR-0083, the configuration), while M13 is still open and its
step 8 records the one new format of its bundle (ADR-0059). Two (F1, F2) are rules the plan already meant to keep as
data: one file of the owners of the policies in `spec/data/`, read by one test that replaces three (M17, `tasks.md`).

## Considered Options

1. ADR-0083 before M12: inside M13, before its step 8, so that one new format carries the bundle of M13, the
   configuration as JSON and the field `format`; ADR-0059's allowance covers them until then.
2. ADR-0083 after M12: its own new number later; the disk of the real restore gets a format with `config.toml`.

For F1 and F2: a new milestone M18, or the row of M17 widened.

## Decision Outcome

Option 1 ("ADR-0083 до M12 да", 2026-11-29), and a new milestone M18 ("M18"):

- F3, F5 (the module of storage) and ADR-0083 are carried out inside M13, before its step 8. ADR-0059 is amended:
  while the folder of M13 exists, the allowance of the writer's test also covers the configuration on the disk
  (`config.json` in place of `config.toml`) and the field `format` of the program's own files, and still no build is
  installed on the host. Step 8 records them in the one new format.
- **M18, the owners of the policies:** the file of the owners in `spec/data/`, the one test that reads it, F1 as its
  rows (the deletes of the standard library by owner, E.10), F2 the list of mutated modules derived from it, and the
  hook `commit-msg` reading `spec/data/`. The engine is the project's own test of the AST: ruff's `banned-api` frees a
  file from every banned name at once, not from one.
- M17 closes when the rewrites are items of the plan, the values of D1 to D9 have their place, and `scan_policies.py`
  is removed.

### Consequences

- Good: one new number of the format for three changes, and the disk of M12 written in it.
- Bad: M13 takes longer, and M12, which waits for it, starts later.

### Confirmation

`tests/test_disk_format.py::Writers.test_this_version_writes_the_newest_golden_files_byte_for_byte`;
`tests/test_architecture.py::Policies.test_each_policy_is_kept_outside_its_owners_and_exceptions`,
`tests/test_measure.py::MutatedModules.test_every_owner_of_a_delete_is_mutated_and_every_other_says_why`.

## Prior art

- **Semantic Versioning 2.0.0**, item 8: incompatible changes raise the major version, and are gathered into one
  release rather than one number each (from knowledge, to check). Taken: one new number of the format for the
  changes of M13.
- **ADR-0059** itself: an allowance of the writer's test while a change runs, ended by the move of its folder.

## More Information

ADR-0059, ADR-0083, ADR-0039, 4.2, 4.3, E.10, E.15, 10.5, 10.9, 10.10.
