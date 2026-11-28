# M17 step 2: the source of each architectural decision

The D of section 1 and the records of type `decision` that are not rejected, by the two axes of step 0 (ADR-0074),
in the form of the table of modules of E.10 (ADR-0076): why (`core` with the decision of the user it is, or
`supporting`, `generic`), how (`dependency`, `prior art`, `own`), and the source. `(searched)` is a model found by
the search of 2026-11-29, `(record)` one the record itself names, `(to check)` one named from knowledge; `candidate:`
names a dependency or model found and not taken (the sign of ADR-0075). Where these values are kept for good, and
whether they go into the records as a section `## Prior art`, is open (ADR-0077): until then this file holds them,
and no test reads it.

Some decisions of the spec are older than the log (appendix B) and have no record; the ones the plan names in step 2
are rows too, by their section.

## The D of section 1

| Decision | Why | How | Source |
|---|---|---|---|
| D1 btrbk is the engine | core (D1) | dependency | btrbk; `btrfs send/receive` where btrbk has no function (ADR-0036) |
| D2 `home` and `var` both snapshotted | core (D2) | own | needs its own: the layout of 3.1; snapper and Timeshift snapshot `@` and `@home` (searched), the system there is not an image |
| D3 restored from lists and recipes | core (D3) | prior art | the image as the recipe of the system (rpm-ostree, bootc), `/etc` as its difference from the image (`ostree admin config-diff`) (searched); replaced for `/etc`, `var` and the accounts by ADR-0042 |
| D4 exclusion by a nested subvolume | core (D4) | prior art | a btrfs snapshot does not enter a nested subvolume, and the Arch wiki on snapper: filters do not exclude, use subvolumes (searched); taken: the exclusion as a subvolume |
| D5 LUKS2 with a passphrase and a key file | core (D5) | dependency | `cryptsetup`, two key slots of LUKS2; the key file on the encrypted system disk as crypttab's key files (to check) |
| D6 disks only by UUID, after enrollment | core (D6) | prior art | fstab and crypttab name a disk by `UUID=`; GitHub's typed name before a deletion (searched, E.10 `disk`) |
| D7 nothing deleted; the old state kept under a new name | core (D7) | prior art | ostree keeps the previous deployment; `renameat2(RENAME_EXCHANGE)`, which `mv --exchange` and util-linux `exch` wrap (searched); `terraform plan` then `apply` (searched); rpm's `.rpmsave` (to check) |
| D8 `list` and `restore path` on any Linux | core (D8) | own | needs its own: the backup is read where the tool is not installed (2.1) |
| D9 a mirror, not an archive | core (D9) | prior art | a mirror of the newest state with `rsync --delete`, btrbk's `target_preserve_min latest` (to check); taken: the newest only, savepoints apart |

## Decisions older than the log

| Decision | Why | How | Source |
|---|---|---|---|
| E.10 the table of imports, held by `test_architecture` | supporting | own | searched: import-linter, its `layers` and `forbidden` contracts in a config file (searched), ArchUnit (Java); candidate: import-linter in the development zone (ADR-0013); the table of E.10 would then be its config, or generate it |
| E.10 the owners of external commands | supporting | own | searched: import-linter checks imports, not the commands a module builds; nothing found for literals |
| 7.2 a restore that continues after a reboot | supporting | prior art | checkpoint and restart: a record per finished step, a step marked done after its check, safe to run again, a hook that starts it after the reboot (searched; installer frameworks, Jenkins); taken: all four, the hook being XDG autostart |
| Section 8 planned, shown, confirmed | supporting | prior art | `terraform plan` and `apply` (searched); apt, dnf (section 8) |

## The records

| Decision | Why | How | Source |
|---|---|---|---|
| ADR-0001 a log of MADR records | generic | prior art | MADR 4.0 (record) |
| ADR-0002 how the log is kept (proposed) | generic | prior art | MADR, the ADR tools compared on 2026-11-26 (record) |
| ADR-0003 the disk prefix defined once | supporting | prior art | one fact in one place (the spec's rule 1, DRY) |
| ADR-0004 the Fedora Atomic Desktops a secondary goal | core (ADR-0004) | own | needs its own: the scope |
| ADR-0005 phase B of `home` moved (proposed, deferred) | supporting | own | needs its own: the layout of the code |
| ADR-0006 one function says whether SELinux is on | supporting | prior art | one fact in one place |
| ADR-0007 `bazzite` only where it means something | supporting | own | needs its own: the scope of ADR-0004 in the code |
| ADR-0008 the SELinux commands in the table of owners | supporting | own | searched: as for the owners of E.10 |
| ADR-0009 shellcheck | generic | dependency | shellcheck |
| ADR-0010 only `test_restore` copies `lib/flatpak` | supporting | own | needs its own: the writes of the VM tests (E.15) |
| ADR-0011 every reader fuzzed or exempted | supporting | prior art | fuzzing of parsers (OSS-Fuzz, Atheris) (to check); the fuzzer itself standard library only; candidate: Atheris (ADR-0028) |
| ADR-0012 the readers of the disk fuzzed | supporting | prior art | as ADR-0011 |
| ADR-0013 development takes the best tool | supporting | own | needs its own: the rule of a zone (4.3) |
| ADR-0014 Hypothesis | generic | dependency | Hypothesis |
| ADR-0015 a pure-Python dependency packed into the file | supporting | prior art | vendoring into a zipapp, as pip's `_vendor` and shiv or pex (to check) |
| ADR-0016 three zones | supporting | own | needs its own: the aims of this project (4.3) |
| ADR-0017 mutation and fuzzing before a milestone closes | generic | dependency | mutmut, the fuzzer of ADR-0011 |
| ADR-0018 the dist directory defined once | supporting | prior art | one fact in one place |
| ADR-0019 the digest of a staged deployment checked on the host | supporting | own | needs its own: a fact of rpm-ostree to observe |
| ADR-0020 inputs that crashed a reader kept | generic | prior art | the regression corpus of libFuzzer and OSS-Fuzz, Hypothesis's example database (to check) |
| ADR-0021 every file under its linter | generic | dependency | ruff, shellcheck |
| ADR-0022 the mutated modules are those of data safety | supporting | own | needs its own: which modules guard the data |
| ADR-0023 a map of the layers of checking | supporting | prior art | the Swiss cheese model of layered defences (to check) |
| ADR-0024 the virtual environment in `pyproject.toml` | generic | dependency | `pyproject.toml` (PEP 621) |
| ADR-0028 coverage-guided fuzzing with Atheris (proposed) | generic | dependency | Atheris |
| ADR-0032 the test files by zone | supporting | own | needs its own: the zones of 4.3 |
| ADR-0033 the zone from a rule, exceptions next to it | supporting | prior art | ArchUnit's violation store, ruff's `per-file-ignores`, import-linter (record) |
| ADR-0034 golden files frozen | supporting | prior art | golden and snapshot tests (to check); a format number (E.2) |
| ADR-0036 the vision: the working state, btrbk and the system's tools as engines | core (ADR-0036) | own | needs its own: the vision |
| ADR-0037 the flagships | core (ADR-0037) | own | needs its own: the images tested |
| ADR-0038 where a non-flagship is warned (proposed) | supporting | own | needs its own: where a person reads it |
| ADR-0039 `snapshots/<subvolume>` on the disk | supporting | own | needs its own: a neutral name (ADR-0004) |
| ADR-0040 how `list` shows the image | supporting | own | needs its own: the width of a row; its prior art, M16 (ADR-0068) |
| ADR-0041 one supervised real restore | supporting | prior art | the restore drill: a backup is known only once restored (to check) |
| ADR-0042 the restored system is the old one, except one list | core (ADR-0042) | prior art | Time Machine writes the exclusions of each backup into it, `.exclusions.plist` with `standardExclusionPaths`, since Big Sur in place of `StdExclusions.plist` (searched); taken: the list in every backup; not: a list of paths only, without reasons |
| ADR-0043 how the list is made and checked | core (ADR-0042) | prior art | `rsync -HAX` for the comparison, mtree rejected (record); the rows by observation |
| ADR-0044 the spec for an agent | supporting | own | needs its own: this spec |
| ADR-0054 no rule about the Read tool | supporting | own | needs its own: this spec |
| ADR-0055 an accepted record sealed by git | generic | prior art | MADR's immutable accepted records, amended by a new one (to check); git as the seal: own |
| ADR-0057 the difference shown whole | core (ADR-0057) | prior art | `git status`, `git diff --dirstat`, dust (ADR-0071) |
| ADR-0058 the layout of a folder of a change | generic | prior art | OpenSpec's `changes/` with proposal, tasks and deltas (record) |
| ADR-0059 the test of the writer relaxed while M13 runs | supporting | own | needs its own: a format in change |
| ADR-0060 details of the first list | core (ADR-0042) | own | needs its own: ADR-0042 |
| ADR-0061 the same machine and the question of the identity | core (ADR-0061) | prior art | VMware's "I moved it" (the UUID and the MAC kept) or "I copied it" (new ones) (searched); taken: one question decides the identity; not: asked without a default (here the default comes from `same_machine`) |
| ADR-0062 what the observation of installations changed | core (ADR-0042) | own | needs its own: observed (E.20) |
| ADR-0063 the old password, `var` received | core (ADR-0063) | prior art | Migration Assistant: an account of the same name renamed or replaced (searched); taken: the old account wins on the same name |
| ADR-0064 the choices of step 3 of M13 | core (ADR-0064) | own | needs its own: ADR-0042 |
| ADR-0065 a file written by both systems stays the fresh one | core (ADR-0065) | prior art | the three-way merge of `/etc` by ostree: a changed file is kept, an unchanged one follows the new default (searched); taken: what one side changed wins; not: ostree's local side winning on both (here the fresh one wins) |
| ADR-0066 the receiving system keeps booting | core (ADR-0066) | prior art | greenboot: required health checks at each boot, a boot counter of the bootloader, `rpm-ostree rollback` after failed boots (searched); candidate: greenboot, if it is in the image (to check; 2.1 forbids layering) |
| ADR-0067 a written behaviour has its prior art | supporting | prior art | the "Prior art" section of the Rust RFCs (record) |
| ADR-0068 the output checked against practice | supporting | prior art | clig.dev, GNU (record) |
| ADR-0069 one format of sizes, one way of aligning (proposed) | generic | prior art | (record) |
| ADR-0070 the list shown where only the backup exists (proposed) | core (ADR-0042) | prior art | (record) |
| ADR-0071 the whole difference before and after (proposed) | core (ADR-0057) | prior art | (record) |
| ADR-0072 the wording of the identity (proposed) | core (ADR-0061) | prior art | (record) |
| ADR-0073 the inventory, a milestone | supporting | own | needs its own: this project |
| ADR-0074 the two axes | supporting | prior art | strategic DDD, Wardley maps (record, checked by ADR-0075) |
| ADR-0075 the rules checked (proposed) | supporting | prior art | (record) |
| ADR-0076 the sources kept in E.10 (proposed) | supporting | prior art | FIT, fitness functions (record) |

## What the table shows

- **Counts** (2026-11-29): 13 rows of section 1 and older, 59 records. The core is the D of section 1 and the
  records of the restore by the list (ADR-0042, ADR-0057, ADR-0061, ADR-0063 to ADR-0066); most of them now have a
  model found by the search, and none of them is a model taken whole: what the project adds is named under "not".
- **By the sign of ADR-0075:** import-linter for the table of imports of E.10 (development zone, ADR-0013), Atheris
  (ADR-0011, ADR-0028, already a proposed record), greenboot for ADR-0066 (M15; whether it is in the image is to
  check).
- **Still to check** (named from knowledge): crypttab's key files (D5), rpm's `.rpmsave` (D7), btrbk's
  `target_preserve_min latest` (D9), OSS-Fuzz and Atheris (ADR-0011), vendoring into a zipapp (ADR-0015), the
  regression corpus (ADR-0020), the Swiss cheese model (ADR-0023), golden tests (ADR-0034), the restore drill
  (ADR-0041), MADR's immutable records (ADR-0055). None of them changes a value of how: each is a model of a
  decision already made.
- **The question of the user** (ADR-0074): whether every architectural record gets the section `## Prior art`. The
  table above is what that section would hold; ADR-0077 sets out the options.
