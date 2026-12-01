---
id: ADR-0096
type: decision
status: accepted
decision-makers: [user]
tags: [development, layout]
---

# ADR-0096: The name of the program in one place; the internal names neutral

## Context and Problem Statement

The user (2026-12-01) means to rename the program soon, the new name not chosen yet, and asked whether the name is a
variable or a literal everywhere. Counted on 2026-12-01: no variable; 183 strings of the code (docstrings left out)
in 34 of its 35 files hold `smartsnap`, about 30 of them as constants of paths and labels, each spelling the name
again (`STATE_PATH = "/var/lib/smartsnap/state.json"`); the only name derived from another is the identifier of the
journal in `notify` (from `INSTALL_BIN`). Outside the code: 534 in the unit tests, 140 in the VM tests, 107 in the
tools, 430 in the spec.

The name has two roles. **Shown to a person**: the command, the help, the messages, the titles of the
notifications. **Written on a system and on the backup disk**, by which the program finds its own: the label of the
LUKS container and of its btrfs, the marker `.smartsnap-target`, the folder on the disk, `/etc/smartsnap`,
`/var/lib/smartsnap`, the capture bundle in `home`, the units, the udev rule, the mappings. A rename of the second
kind leaves a prepared disk, its snapshots and the old timers unknown to the new version.

## Decision Outcome

The user (2026-12-01), on the cases of prior art below: "со следствиями согласен, Папку пакета src/smartsnap/ можно
оставить", then "запиши M20". It is M20 (10.12), before M12.

- **One constant of the name**, `NAME` in `src/smartsnap/__init__.py` beside `__version__`; every name shown to a
  person and every name written on a system or a disk is built from it.
- **The internal names are neutral**: what no person sees has no need of the name (the class of the program's
  errors, the variables of the development tools, the data of the tests, the docstrings and comments, which say
  "the program").
- **A test**: the name written anywhere in the code but the constant fails it, in strings, docstrings and comments.
- **The package directory stays `src/smartsnap/`** (the user): an import name that outlives the product name is
  common, and no code of others imports it.
- **The rename is a clean break** (the user): no reading of the old names, no migration. It is done before M12,
  whose real backup disk would otherwise carry the old names and need one.

### Consequences

- The rename of the code becomes one line; the tests and the spec keep the name as a literal (E.15: an expected
  value comes from the spec or a recording, not from the code) and take one replacement, the historical records
  (`history/`, the journal, the accepted records) none.
- The recorded disk formats (`tests/fixtures/disk-format-*`) and the records of the systems are recorded again on
  the day of the rename, not replaced in their text.
- The cache of the prepared VM source is keyed by what goes into it, so renamed test data builds it again by itself.

### Confirmation

Done 2026-12-01: `tests/test_architecture.py::LayoutTests.test_the_name_of_the_program_is_written_in_one_place` fails on the name written outside `NAME`, and
`tests/test_architecture.py::LayoutTests.test_the_name_check_finds_a_planted_name` finds a planted one; the unit tests
keep their expected values (only the renamed identifiers and test data changed in them, the check of the imports
learned that `NAME` is not a module, and the two tests of the name were added); every VM test passed (E.20).

## Prior art

Searched 2026-12-01.

- **One place for the name and the version**: autoconf `AC_INIT(package, version)` defines them once for the build,
  and `AC_ARG_PROGRAM` renames the installed programs
  ([Transforming Names](https://gnu.org/software/autoconf/manual/html_node/Transforming-Names.html)); Meson builds
  paths from `meson.project_name()`; argparse fills `%(prog)s` from `prog=`
  ([argparse](https://docs.python.org/3/library/argparse.html)). Taken: one constant, the help through `%(prog)s`.
- **A name shown, a name internal**: Firefox's build has `MOZ_APP_DISPLAYNAME`, which changes with the brand, and
  `MOZ_APP_NAME`, which Debian's Iceweasel kept as `firefox` since extensions and profiles depended on it
  ([bug 525882](https://bugzilla.mozilla.org/show_bug.cgi?id=525882)). Pillow kept `import PIL` to stay a drop-in
  replacement, and calls a rename of the module a large breaking change
  ([about](https://Pillow.readthedocs.io/en/stable/about.html)). OpenTofu renamed its command `tofu` and kept the
  block `terraform {}` ([settings](https://opentofu.org/docs/language/settings/)). Taken: the package directory kept;
  the internal names made neutral now, so that no rename has to keep them.
- **A full rename of the code**: OpenSearch renamed `org.elasticsearch` to `org.opensearch` with its classes, methods
  and variables, warned not to break rolling upgrades, and authors of plugins called it a lot of work
  ([UPGRADING](https://github.com/opensearch-project/opensearch-plugins/blob/main/UPGRADING.md)); Forgejo replaced the
  module path `code.gitea.io/gitea` in a mass change and renamed its binary and unit, while `GITEA_WORK_DIR` stayed
  ([forking forward](https://forgejo.org/2024-02-forking-forward/)); Podman was `kpod` and was renamed while it had
  few users ([announcement](https://medium.com/cri-o/f06109b96374)). Taken: rename before there are users and data.
- **A rename with the old names kept**: MariaDB moved `mysql*` to `mariadb*` with links from the old names; scripts
  watching `mysqld` still broke, and users objected to removing the links
  ([MDEV-21303](https://jira.mariadb.org/browse/MDEV-21303)). Not taken: a clean break, before the first real disk.
- **A variable is not enough**: Chromium's `BRANDING` file feeds the build's product names
  ([branding.gni](https://cobalt.googlesource.com/cobalt/+/refs/heads/master/build/util/branding.gni)), yet a
  developer renaming it found the name also written in `chrome_constants.cc`
  ([chromium-dev](https://groups.google.com/a/chromium.org/g/chromium-dev/c/BuBh92fj2GY)). Taken: the test.
