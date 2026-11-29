---
id: ADR-0059
type: decision
status: accepted
decision-makers: [user]
tags: [development, disk-format, restore]
amends: ADR-0034
amended_by: ADR-0084
---

# ADR-0059: While M13 runs, the bundle may differ from format 1; the new format is recorded once, at its end

## Context and Problem Statement

Step 1 of M13 adds `differences.json` to the bundle, and step 3 adds more (the export of the local changes of
SELinux, what the merge of the accounts needs). `manifest.json` lists every file of the bundle with its sha256, so
any added file changes it; `test_disk_format` asks that this version writes format 1 byte for byte, and ADR-0034
forbids changing the golden files. So E.2's "a change only adds" cannot be carried out in format 1, and a new format
at each step of M13 would record formats that nobody needs.

## Considered Options

1. A bundle of format 2 at step 1, and another at each step that changes it.
2. The writer's test compares format 1 as a subset of what is written, for good.
3. Keep `differences.json` outside the manifest.
4. Relax the writer's test for the bundle while M13 runs, narrowly, and record the new format once at its end
   (chosen; the user's proposal).

## Decision Outcome

Option 4 ("по моему проще временно ослабить тест, оставить висящее напоминание/вопрос и закрыть его когда изменения
по этой зоне будут завершены", then "да, делай"):

- While `spec/changes/m13-list-of-differences/` exists, the byte-for-byte test of the writer does not compare
  `capture/manifest.json` and accepts files added under `capture/`. Every other file of format 1 is compared as
  before; the readers still read the golden files of format 1; ADR-0034's frozen golden files are not touched.
- The allowance ends by itself: when the folder of M13 moves to `history/changes/`, the test is strict again and
  fails until the new format is recorded. So the last step of M13 records the golden files of the new format, beside
  those of format 1, and decides its number against ADR-0039 (which plans a format 2 of the disk for its layout).
- Until then, no build of M13 is installed on the host (`install`): a bundle written to a real disk with the number
  1 and content no golden file describes could not be called a new format afterwards.

Option 1 records formats that nobody needs; option 2 weakens the guard for good; option 3 leaves a file on the disk
outside the check of integrity (E.1).

### Confirmation

`tests/test_disk_format.py::Writers`; the last step of M13 (its `tasks.md`).

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: supporting; how: own (needs its own).
- A format in change.

## More Information

ADR-0034, ADR-0039, ADR-0042, E.2, 10.5.
