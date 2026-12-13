---
id: ADR-0143
type: decision
status: accepted
decision-makers: [user]
tags: [build, cli, install]
revisit-when: two builds that differ cannot be told apart from what they print
---

# ADR-0143: A build names its commit, and `install` says which replaces which

## Context and Problem Statement

On 2026-12-14 the user ran `sudo atom-restore install`, which installed the installed file over itself; the file in
use was of 8 December, and both it and the newest build called themselves `0.1.0-m2`.

## Decision Outcome

Decided by the user on 2026-12-14. `tools/build.py` writes `build.json` into the zipapp: the short commit, its date
and whether `src/` or `tools/build.py` differ from it (E.10). `--version` prints them. The plan of `install` says one
of: the installed build is replaced by this one; the same file; not installed yet; this is the installed file itself,
run the newer one by its path (5.2).

### Consequences

- Good: an old installed copy is seen; no number to raise by hand; one commit still gives the same bytes.
- Bad: two builds of a changed tree on one commit print the same label (the plan compares the files).

### Confirmation

`tests/test_architecture.py::BuildTests`, `tests/test_install.py::WhichBuildTests`.

## What it assumes of the system

Nothing of the target system. The build host has `git`; without a work tree the build says `build unknown`.

## Prior art

Searched 2026-12-14. [SOURCE_DATE_EPOCH](https://reproducible-builds.org/docs/source-date-epoch/) advises the date of
the latest commit for a reproducible build; setuptools-scm marks a changed tree in the version. Both taken. Nothing
was found on doing it for a zipapp. That package managers show the old and the new version is from memory.
