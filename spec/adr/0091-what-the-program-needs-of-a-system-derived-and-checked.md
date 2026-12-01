---
id: ADR-0091
type: decision
status: accepted
decision-makers: [user]
tags: [development, preflight, testing]
---

# ADR-0091: What the program needs of a system is derived from the code and checked against each system's record

## Context and Problem Statement

Q33 (2026-11-30): btrbk is a Perl script and a fresh Fedora Kinoite 44 has no Perl, so `send` cannot run on a
system ADR-0037 promised to support. Nothing caught it: "Python and perl are already in the image" was a fact about
Bazzite in the journal of 2026-11-15, never a requirement; ADR-0037 widened the systems without checking what the
program needs of them; Kinoite was installed in the VM (M9) only to record fixtures; the check that would have run
the program there, step 2 of M11, waits for Fedora 46 as a whole. A list of needs written by hand would go stale
the same way (the user: "опять хардтекст а не проверка того что реально есть").

## Decision Outcome

The user (2026-11-30), on the proposal: "да, делай до M16".

- **The needs are derived, not written** (`tools/environment.py needs`): the commands the code runs, read from the
  argv given to `Runner.run` and `Runner.pipe` and followed through names, loops, parameters, the functions that
  build them and the shell scripts the program runs; and the interpreter of each file the program carries (itself,
  btrbk), read from its first line. A command whose every call is in a `try` that catches its failure and does not
  raise it on is optional (the program goes on without it). A call the reader cannot follow fails the test: a
  command must be readable from the code.
- **What a system has is recorded, not remembered** (`tools/environment.py record NAME`): an overlay of the VM base
  NAME is booted and asked, for every need, `command -v`; the record, with its os-release, is
  `tests/fixtures/environment-<name>.json`. Recorded: `base` (Bazzite 44), `base3` (Bazzite 45), `kinoite`
  (Fedora Kinoite 44).
- **The test** (`tests/test_environment.py`): every record has asked for every need (else: record it again); every
  system has every required need, or a row of `spec/data/environment.json` says why not and what decides it; a row
  goes when the system has the thing or the program no longer needs it.
- **The program says what is missing**: a script whose interpreter is not on the system is named with its
  interpreter (`runner.not_found`), not "command not found" (E.5).
- **A decision that widens the systems the program supports** records each new system first and passes this test
  on it, before its other steps; it is not deferred with them.

### Consequences

- The check of 2026-11-26 would have failed on the day Kinoite was installed: "kinoite lacks /usr/bin/perl, needed
  by the first line of btrbk".
- Known gap: what btrbk itself runs (`btrfs`, which smartsnap needs too, and the tools of options smartsnap does not
  configure) is not derived; its interpreter is.
- A new command in the code that a record has not asked for fails the test until the systems are recorded again
  (three boots, a few minutes, little written).

### Confirmation

`tests/test_environment.py` (the reader on small modules of its own; the systems by their records);
`tests/test_runner.py::RunnerTests::test_a_script_whose_interpreter_is_missing_is_named_with_its_interpreter`.

## Prior art

- **rpm's dependency generators** ([rpm.org](https://rpm.org/docs/4.19.x/manual/dependency_generators.html)): the
  requirements of a package are derived per file; a script's first line becomes a requirement of the interpreter's
  path (`/usr/bin/perl`), and a first line that is not `#!` is skipped (Red Hat bug 1020164). Taken: the interpreter
  from the first line, as a path asked of the system.
- **Debian's `dpkg-shlibdeps`, lintian** ([dh_shlibdeps(1)](https://man7.org/linux/man-pages/man1/dh_shlibdeps.1.html)):
  libraries are derived; the commands a script runs are written into `Depends` by hand, and nothing checks them.
  Not taken: here they are derived from the code (own), because the program is not a package of the image and
  nothing is layered on it, so no package manager resolves them.
- **AppImage's excludelist** ([docs.appimage.org](https://docs.appimage.org/reference/best-practices.html)): a
  curated list of what is assumed present on the systems, with a comment per entry and notes where a system lacks
  one. Taken: `spec/data/environment.json`, a row per known lack with its reason.
- **Inspecting a bootc image without booting it** ([Fedora bootc](https://doc.fedoraproject.org/el/bootc/getting-started)):
  `podman run --rm IMAGE` runs a command in the image as a container. Not taken now (the VM bases exist and are
  what runs); the way for a system that has no VM base yet, such as Silverblue in step 2 of M11.
- **bash**: a script whose interpreter is missing is reported as "bad interpreter", naming both. Taken for
  `runner.not_found`.
