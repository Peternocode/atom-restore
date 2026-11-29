---
id: ADR-0037
type: decision
status: accepted
decision-makers: [user]
tags: [scope, vision]
amended_by: ADR-0038
---

# ADR-0037: Bazzite, Silverblue and Kinoite are supported; other images get a warning

## Context and Problem Statement

Which systems of the Fedora Atomic family to support (2026-11-26). Measured by countme and by the projects
themselves (orders of magnitude, numbers of different years): Bazzite about 27–30 thousand systems a week, Silverblue
about 4 thousand, Kinoite about 1.6 thousand (September 2024), Aurora and Bluefin about 2 thousand each; Sway, Budgie
and COSMIC Atomic small, and Fedora dropped XFCE and LXQt Atomic in F43. Bazzite, Aurora and Bluefin are Universal
Blue, not Fedora; Bazzite is the largest of the family. Fedora plans to build and install its Atomic Desktops from
bootable container images (target F46); its ISOs today install an ostree branch, which smartsnap refuses (Q26 (a)).

## Considered Options

1. Every system of the family, by mechanism.
2. The flagships, and the others refused.
3. The flagships, and the others used with a warning (chosen).

## Decision Outcome

Option 3: "поддерживаем флагманов, остальные форкнут если надо будет", with the assistant's corrections the user
accepted ("да"): the others pass with a warning that they are untested, not a refusal, as smartsnap does not tell the
person how to set up their system (Q26 (c)); Silverblue and Kinoite come when Fedora installs them from container
images, so that Q26 (b) is built only if installs from a branch must still be restored then. Forking assumes a
licence and a public repository, which do not exist yet: Q27.

### Confirmation

The warning of step 1 of M11 (E.5, ADR-0038): `tests/test_preflight.py::PreflightTests.test_another_image_passes_the_checks_with_a_warning_that_names_it`,
`tests/test_install.py::PlanTests.test_an_image_that_is_not_a_flagship_is_installed_with_a_warning`,
`tests/test_restore_system.py::DiskAndPoolTests.test_a_system_that_is_not_a_flagship_is_restored_onto_with_a_warning`.
Silverblue and Kinoite in the table: pending, step 2 of M11.

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: core; how: own (needs its own).
- The images tested.
