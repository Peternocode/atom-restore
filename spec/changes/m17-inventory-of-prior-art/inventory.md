# M17: what the inventory shows

A reading of the data of steps 1 and 2 on 2026-11-29, for the review of the architecture (step 4): the modules in
`spec/data/sources.json` (E.10, ADR-0076), the decisions in `decisions.json` of this folder and in the records (ADR-0077). The counts are
of that day; the files are the source.

## The modules (step 1)

41 modules, 84 parts. Why: core 16, supporting 15, generic 10. How: own 37, dependency 25, prior art 22.

**The parts to look at again** (the sign, ADR-0075: `generic` made as `own`, or a part with a `candidate` in
`sources.json`): the comparisons of trees (`fstree`, `compare`: rsync, `du`), the edits of TOML (`config_edit`:
tomlkit, moot if Q31 makes `config.toml` an inner format), the questions to btrfs (`parsers`, `context`:
python-btrfs, its licence Q27), the check of fstab (`restore_system`: `findmnt --verify` for `UUID=`).

The supporting parts made as own with nothing found (`errors`, most of `parsers`, `config`, `context`, `preflight`,
`render`, `install`, `state`, `check`, `snapshots`, `status`) say why nothing outside does it, or what was searched
(jsonschema and pydantic are not pure Python, sysexits.h is deprecated, `btrbk list` needs btrbk, which D8 does not
assume): expected by ADR-0075.

The value is where the user's decisions are: the mirror (D9: `send`, `savepoint`, `snapshot`), the disk (D5, D6),
the exclusions (D4) and the restore by the list (ADR-0042, ADR-0057, ADR-0061, ADR-0063). Their own parts are mostly
the decision itself; what they do is mostly a tool of the image (btrbk, cryptsetup, rpm-ostree, `btrfs send/receive`).

## The decisions (step 2)

72 entries: the D of section 1, four older decisions, 59 records. The core is the D and the records of the restore
by the list (ADR-0042, ADR-0057, ADR-0061, ADR-0063 to ADR-0066); most have a model found by the search, none is a
model taken whole: what the project adds is said in its source ("not ...").

**With a candidate:** import-linter for the table of imports of E.10 (development zone, ADR-0013), Atheris
(ADR-0011, already ADR-0028), greenboot for ADR-0066 (M15; whether it is in the image is to check).

## Models still to check

Named from knowledge, marked `(to check)` in the two files: pydantic's core (`config`); the system exclusions of Time
Machine and checkpoint and restart were searched in step 2; crypttab's key files (D5), rpm's `.rpmsave` (D7), btrbk's
`target_preserve_min latest` (D9), OSS-Fuzz (ADR-0011), vendoring into a zipapp (ADR-0015), the regression corpus
(ADR-0020), the Swiss cheese model (ADR-0023), golden tests (ADR-0034), the restore drill (ADR-0041), MADR's
immutable records (ADR-0055), a traceability matrix (7), OpenAPI and Concordion (step 3). None changes a value of how.
