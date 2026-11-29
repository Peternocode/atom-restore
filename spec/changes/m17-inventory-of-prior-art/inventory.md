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

## The data the program keeps (found 2026-11-29, after steps 1 to 3)

Step 3 read the parts of the spec that tests read; the files the program writes were outside it, though ADR-0079
names them ("data the program keeps") and its Confirmation left them to "items of the plan" that were never listed.
Reading `src/smartsnap/` for the configuration (Q31) found:

- **Serialization is in every module that writes**, not in one owner: `json.dumps` in about ten modules (`state`,
  `savepoint`, `capture`, `progress`, `compare`, `restore_etc`, `differences`, `send`, `target`, and `status` and
  `snapshots` for `--json`), with options that drifted apart: indent 2 or 1, no `sort_keys` in `savepoint`,
  `ensure_ascii=False` only there, `allow_nan=False` nowhere. The atomic write has one owner (`files.atomic_write`);
  the serialization has none.
- **The field of the version has two names**: `version` in `state.json` and `savepoints.json`, `format` in the
  marker, the bundle and the state of a restore.
- **The model in memory** is typed for the configuration (`config.Config` and its dataclasses) and a plain dict for
  the state (`state.check_shape` checks the types of the keys it reads). The configuration is read through its model
  and written as text (`config_edit`).
- **A hand edit of `send_every` or `target_keep` takes effect only after `install`** (ADR-0083): `render_all` is
  written to the system by `install` alone, and `check` does not compare the generated files with the configuration.
- **The data that is only in memory** (the plans and rows: `EnrollPlan`, `EtcPlan`, `compare.Line`,
  `differences.Rule`, `send.Sent`) is apart from the files; the readers of outside data are in `parsers` and fuzzed.

**Why no lens saw it.** The import graph has no edge for the standard library; the boundary scan of the skill
`architecture-health` lists commands and system paths only; the copies never changed together, they drifted; the
duplicate check of pylint needs five equal lines; and each row of `sources.json` is right ("`json`: dependency"),
the defect is in their sum. The class is **Scattered Functionality** (Garcia, Popescu, Edwards, Medvidovic, "Toward
a Catalogue of Architectural Bad Smells", QoSA 2009: one concern shared by several components that also do other
things; the definition from the group's slides and a thesis that cites it), seen at a change as **Shotgun Surgery**
(Fowler), and DRY as knowledge, not as code. The lens it needs, the owner of a policy, is the new item of step 4.

**Prior art of the remedy** (`WebSearch`, standard mode, 2026-11-29):

- **Home Assistant's `Store`** (`homeassistant/helpers/storage.py`; the developers' blog, 2022-07-08 and
  2023-12-18): one helper for every JSON file the program keeps, with `version`, `minor_version` and a key, an
  atomic write, a migration called when the version differs, generic over the type of its data since 2022.8. Taken:
  one owner, one field of the version, a check when read. Not taken: migrations (the old model is not read, ADR-0083).
- **restic's `config`** (its design document): a JSON document whose version is checked first; an unknown one stops
  the run. As the marker and the bundle do already.
- **Python's `json`** (its documentation; bpo-40633): `allow_nan=True` by default writes `NaN` and `Infinity`, which
  are not JSON, and `json.loads` accepts them unless `parse_constant` refuses them: the reader needs the check as much
  as the writer.
- **RFC 8785 (JCS)**: canonical JSON for hashes and signatures, the same bytes from any language (keys by UTF-16 code
  units, ECMAScript numbers). Not needed: a stable diff of the program's own files needs `indent` and `sort_keys`; a
  hash of JSON, if one comes, is another function.
- **Dataclasses**: `dataclasses.asdict` is in the standard library, its inverse is not and is written by hand over
  `fields()` (python-wyoming's `dataclasses_json`; dataclass-wizard and others are packages, D8). As `config_from_dict`.
- **FHS 3.0, ostree and bootc**: `/etc` the configuration, `/var/lib` the state; ostree merges `/etc` three ways and
  leaves `/var` alone. The files of smartsnap are already split so.
- **The check of an owner**: ruff's `banned-api` (TID251), tried on 2026-11-29 with ruff 0.17.6 in the venv, finds
  `json.dumps` after `import json`, after `from json import dumps` and through an alias, leaves `json.loads`, misses
  `getattr(json, "dumps")`; its `per-file-ignores` frees the owner of every banned name, not of one. ArchUnit has the
  class of rule ("only classes in X may call Y") for Java; import-linter checks imports, not calls.

The proposal for the review: one module of storage (`write_json` with the options of ADR-0079 and
`allow_nan=False`; `read_json` with `parse_constant`, the field `format` and a refusal of another one), one field
`format` in every file, a typed model for the state as for the configuration, and the configuration as JSON
(ADR-0083).
