---
id: ADR-0038
type: decision
status: accepted
decision-makers: [user]
tags: [scope, preflight]
amends: ADR-0037
revisit-when: the user reads the choices below, or Fedora's images of Silverblue and Kinoite exist (M11 step 2)
---

# ADR-0038: Where and how an image that is not a flagship is warned about

## Context and Problem Statement

ADR-0037 says that an image that is not a flagship is used with a warning, not refused. Writing it (M11 step 1,
10.3) needed choices that ADR-0037 does not make; they are the assistant's and are kept apart here.

## Considered Options

- Where: every command with the preflight; only the commands a person starts and reads (chosen); a check of 2.3
  that passes with a mark.
- The table: by image name with variants as `<image>-<variant>` (chosen); by the name of the operating system in
  `/usr/lib/os-release`; by the registry organisation (`ghcr.io/ublue-os/`).

## Decision Outcome

Chosen by the assistant (M11 step 1); accepted by the user on 2026-12-12 ("да"). Its prior art is the `own` row of
`preflight` in `spec/data/sources.json`: to be searched when Fedora's Silverblue and Kinoite images exist (M11 step 2).

- **`install` and `restore system` warn; `send` and the rest do not.** `send` runs from its timer and from udev,
  where nobody reads a line, and a notification for it at every run would teach the person to ignore
  notifications; the person saw the warning at `install`. `restore system` warns about the system it restores
  onto, the booted image; the backup's image is compared with it in A2 (7.3).
- **Not a check of 2.3**, a function beside them (`preflight.untested_image_warning`): a check either passes or
  refuses, and the table of checks stays the list of refusals. It reads `rpm-ostree status --json` again (once
  more per command), which keeps the checks' interface as it is; a status that cannot be read, or an ostree branch,
  gives no warning, since the check of 2.3 already reports it.
- **The table holds Bazzite alone** (`preflight.FLAGSHIPS`, `ghcr.io/ublue-os/bazzite` and `…/bazzite-*`): the names
  of Fedora's images of Silverblue and Kinoite are not known yet (10.3). An image built on Bazzite under another
  name (`ghcr.io/someone/my-bazzite`) gets the warning: nobody tested it. `os-release` was not taken: a derived
  image keeps the `ID` of its base, so it would say "tested" of what was not.
- **The wording** names the image and the tested systems, and says what still protects the person (every plan is
  shown before a change), without telling them to change their system (Q26 (c)).

### Confirmation

`tests/test_preflight.py::PreflightTests.test_a_bazzite_image_and_its_variants_are_flagships`,
`tests/test_preflight.py::PreflightTests.test_a_system_from_an_ostree_branch_keeps_the_refusal_and_gets_no_warning`,
`tests/test_restore_system.py::DiskAndPoolTests.test_a_flagship_gets_no_warning`.

## Prior art

From the inventory of M17 (2026-11-29).

- Why: supporting; how: own (needs its own).
- Where a person reads it.

## More Information

ADR-0037; E.5; 10.3.
