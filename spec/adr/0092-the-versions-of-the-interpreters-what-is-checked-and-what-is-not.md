---
id: ADR-0092
type: decision
status: accepted
decision-makers: [user]
tags: [development, preflight, testing]
---

# ADR-0092: The versions of the languages the program runs on: why, what is checked and what is not

## Context and Problem Statement

The program carries no interpreter: the zipapp `smartsnap` is run by the `python3` of the system, and btrbk by its
`perl` (E.11). ADR-0091 checks that they are there; nothing checks which version, and nothing records it. The user
(2026-12-01): what does a control of the versions achieve, and are the versions of the working environment of any
importance?

What is at stake is one failure: the program on the backup disk fails on the system it is run on because that
system's interpreter is another version than the one the code was tested on. A restore is the worst moment for it
(2.1). It comes from two sides:

- **the system is older than the code**: the code calls what the version does not have yet. It concerns the
  portable part (D8: `list` and `restore path` on any Linux with Python 3.9); only its syntax is checked as 3.9
  (`test_architecture`, ruff `py39`), not what of the standard library it calls;
- **the system is newer than the code**: a backup made today is restored on a later image whose Python removed what
  the code uses (Python 3.13 removed `crypt`, `pipes` and the other modules of PEP 594 after their deprecation).

The versions of the working environment matter for one thing only: the unit tests prove the code on the Python they
run on (the host's). The VM tests already run the program on the interpreters of the real images (Bazzite 44 and 45),
which is a check of their versions in fact, though nowhere is it written which versions passed.

## Decision Outcome

The user (2026-12-01), on the proposal and its prior art: "запиши M19 перед M16 и делай ADR-0092 принимаю". It is
M19 (10.11), before M16.

**Intent:** know on which versions of the languages the program was tested, and learn before a person runs it
that a supported system has a version the code does not work on. Not for Python alone (the user, 2026-12-01): for
every language that runs a part of the program, today or later, found by the check itself, not listed by hand.

**What runs a file is derived, for any language.** ADR-0091 already finds the interpreter of each carried file from
its first line, and `sh` from the scripts the code passes to it; a new script in a new language appears there by
itself. Widened:

1. **The carried files are derived too**: today `carried()` of `tools/environment.py` names `smartsnap` and btrbk by
   hand; it is to come from what `install` and the bundle put on a system (E.11), so a file added there is seen.
2. **Each kind of file says what runs it**: a first line `#!` names an interpreter; an ELF binary (a tool carried
   beside the program, such as `pv` might be) names its architecture, its loader and the versions of the C library
   it calls; a file of neither kind fails the test.
3. **A table of the languages** in `spec/data/`, a row per runtime: how a system is asked its version (there is no
   flag common to all: `python3 --version`, `perl -e 'print $^V'`, the loader for the C library), the minimum the
   program states, and how that minimum is derived from the code (a tool per language, or "none" with its reason).
   A runtime the check derives that has no row fails the test: adding a language to the program asks for its row,
   as a new command asks for a record of the systems (ADR-0091).
4. **The version in each record of a system**, for every runtime of the table, and where the record came from: a
   booted VM base, or the image run as a container without installing it (`podman run --rm IMAGE`, the way ADR-0091
   names for a system with no VM base). The test compares each version with the stated minimum.
5. **The modules of a language are needs too**: a present interpreter is not a present language. btrbk `use`s
   `Getopt::Long`, `Time::Local`, `IPC::Open3`, `Cwd` and others, and Fedora ships `perl-interpreter` without the
   core modules, which come with the package `perl` or one by one; the program imports modules of Python's standard
   library, some of which a distribution may ship apart. What the code imports is derived (Python's `import`, Perl's
   `use`) and each record asks the system for it (`python3 -c 'import X'`, `perl -MX -e1`), as rpm derives
   `perl(Time::Local)` from a `use` line.
6. **The minimum derived from the code** where a tool exists for the language; for Python, also for the portable
   part against 3.9 with what it calls of the standard library (D8, today half checked).
7. **A deprecation fails a unit test** where the language has such warnings (Python does): the early sign of what a
   later version removes.

**What it does not control:**

- the system of a particular person: what they layered or removed after installing it; only the program at run time
  sees that (preflight, `runner.not_found`, ADR-0091);
- the behaviour of the system after it boots (services, first boot, automatic updates): a container shows the files
  of an image, not that; it needs the VM;
- images that do not exist yet: a future version is seen only through 3 (deprecations) and when its record is made;
- what btrbk needs of Perl beyond its version (modules): btrbk is not our code; whether Perl is there at all is Q33;
- the versions of the other programs the code reads the output of (`btrfs`, `cryptsetup`, `rpm-ostree`, `flatpak`):
  out of scope of this record; their formats are pinned by the recordings of their output (E.15);
- the version of the host's Python as such: it matters only as the version the unit tests ran on.

### Consequences

- A record made again for a new image shows a change of version as a change of the fixture, in review.
- A deprecation in a new Python fails the unit tests on the host, which is usually newer than the images, so the
  warning comes before an image ships the removal.

### Confirmation

`tests/test_environment.py`: `test_a_write_of_an_executable_file_names_the_file_it_carries`,
`test_the_kind_of_a_file_says_what_runs_it`, `test_an_elf_file_names_its_machine_and_its_loader`,
`test_every_language_of_the_program_has_its_row_and_every_row_is_one`, the module readers and their probe,
`test_every_record_has_asked_the_version_of_every_language`,
`test_every_language_on_a_system_is_of_the_stated_minimum_or_a_known_reason`,
`test_a_deprecation_the_program_runs_into_fails_the_test`; vermin in `tools/lint.sh`.

## Prior art

Searched 2026-12-01, the approach first, then the tools of each part.

**The approach.**

- **rpm's dependency generators** ([rpm.org](https://rpm.org/docs/4.19.x/manual/dependency_generators.html), also in
  ADR-0091): the same shape as a whole. Its file attributes sort each file by its kind (its magic or its path), and
  each kind has its own generator: the interpreter of a script from its first line, `perl(Module)` from Perl's `use`
  lines, the Python distributions a Python file needs, and for an ELF file its libraries with their symbol versions
  (`libc.so.6(GLIBC_2.34)(64bit)`). Taken: a kind per file and one deriving rule per kind (1, 2, 5); its ELF rule for
  a native file. Not taken: rpm leaves a file of a kind it has no rule for without requirements, silently; here it
  fails the test (3), because no package manager stands behind the program to resolve what was missed.
- **A matrix of real targets** (`requires-python` with a CI matrix in Python projects, tox): the range a project
  supports is proven by running it on each version, the stated minimum only declares it. Taken: the records of the
  systems, where the VM tests run, are the proof for the supported images (4); a derived minimum is a floor and an
  early sign, not a proof (6).
- **No single tool** was found that derives the interpreters, the binaries and their minimum versions and checks
  them against systems (searched for one; partial: tugger-binary-analysis maps the symbol versions of an ELF file
  to the oldest distribution that has them; Deptective enumerates the runtime needs of a program by running it).
  So the check stays own (ADR-0091), assembled from these parts.

**The parts.**

- **vermin** ([PyPI](https://pypi.org/project/vermin/)): the minimum Python version of code from its AST and
  heuristics, the standard library included; its README warns of wrong results in some cases and keeps some
  features (union types, `f'{a=}'`) opt-in. Taken for 6 (Python), in the development venv only, as a floor.
- **ruff `target-version`** ([Ruff 0.12](https://astral.sh/blog/ruff-v0.12.0)): a declared version that gates
  syntax, not a detector of what the standard library offers. Kept as it is (`py39`); not enough alone for D8.
- **Perl::MinimumVersion** (`perlver`, [man](https://man.archlinux.org/man/Perl::MinimumVersion.3pm.en)): syntax and
  explicit version statements only, may give a result too low, follows no modules. Not taken: btrbk is not our code,
  states no minimum Perl (its README: "Perl interpreter", "probably already installed";
  [github.com/digint/btrbk](https://github.com/digint/btrbk)) and the VM tests run it on the real Perl of the images.
  For Perl the row says "none" with this reason; its modules (5) are what can be missing.
- **Fedora's split of Perl** ([perl package to install core modules](https://fedoraproject.org/wiki/Changes/perl_Package_to_Install_Core_Modules)):
  since Fedora 27 the package `perl` brings the core modules and `perl-interpreter` is the interpreter alone; its
  packaging rules say to require core modules explicitly, because they move between packages. Taken: 5.
- **auditwheel** ([github.com/pypa/auditwheel](https://github.com/pypa/auditwheel)): checks the versioned symbols of
  the C libraries a binary imports against a policy per tag (manylinux); a binary built against a newer glibc cannot
  be repaired. Taken for an ELF file the program would carry (2): its symbol versions, read with `readelf`, against
  the glibc of each record. No such file is carried today.
- **Python's warnings filter** (`-W error::DeprecationWarning`, unittest's `warnings`): taken for 7.
- **Inspecting a bootc image without booting it** (Fedora bootc, ADR-0091): the source of a record for a system with
  no VM base (4).
- **shellcheck `--shell=sh`**: already run by `tools/lint.sh` over the shell files; the scripts inside Python strings
  are not linted. Noted, not part of this record.
- **binfmt**: the kernel's list of what can run a file (scripts by `#!`, ELF, registered formats); the kinds of 2 are
  the two the images use. Noted only.
