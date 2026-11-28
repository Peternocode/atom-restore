# M17 step 1: what the sources of the modules show

The values are in E.10, "The source of each module" (ADR-0076); this file is what they show on 2026-11-29, for the
review of the architecture (step 4). It is a reading of the table, not a second copy: the counts below are of that
day, and `test_architecture` holds the table, not this file.

## Counts

41 modules, 84 parts.

- **Why:** core 16, supporting 15, generic 10.
- **How, of the parts:** own 37, dependency 25, prior art 22.
- **Why by how:** core and own 19, core and dependency 11, core and prior art 9; supporting and own 16, supporting
  and dependency 9, supporting and prior art 6; generic and prior art 7, generic and dependency 5, generic and own 2.

## The parts to look at again

**By the sign of ADR-0075** (proposed: `generic` made as `own`, or a source that names a candidate):

| Module | Why | How | Part | Candidate |
|---|---|---|---|---|
| `config_edit` | generic | own | appends and inserts into the person's TOML | tomlkit (pure Python; 4.3, ADR-0015) |
| `fstree` | generic | own | comparing two trees | `rsync -n -a -HAX --itemize-changes`, in the image |
| `fstree` | generic | prior art | the size of a tree | `du -sxB1`, in the image |
| `compare` | core | prior art | what differs in a tree | `rsync -n -a -HAX --itemize-changes` |
| `parsers` | supporting | own | `btrfs subvolume show`, `btrfs filesystem du` | python-btrfs (pure Python, LGPL-3.0: Q27) |
| `context` | supporting | dependency | the subvolume questions | python-btrfs |
| `restore_system` | core | own | the check of fstab before the reboot | `findmnt --verify` for `UUID=` (not for `subvol=`) |

**By the sign of ADR-0074** (accepted: `supporting` or `generic` made as `own`), besides the two generic rows above,
the supporting parts made as own: `errors` (the codes, the classes), `parsers` (the three groups), `config` (the
model, the validation), `context` (`Host`, the clock), `preflight` (the checks, the flagships), `render` (the text of
the generated files), `install` (the checks of the layout), `state` (the shape), `check`, `snapshots`, `status`.
All but the `parsers` of btrfs say why nothing outside does it, or what was searched and found nothing that fits
(jsonschema and pydantic are not pure Python, sysexits.h is deprecated, `btrbk list` needs btrbk, which D8 does not
assume): this is the case ADR-0075 proposes to take off the sign.

## Models still to check

Named from knowledge, to be searched in step 2 with the architectural decisions: pydantic's compiled core (`config`,
the validation); the system exclusions of Time Machine (`differences`, the rules); checkpoint and restart
(`progress`); the three-way merge of `/etc` by ostree (`restore_etc`, the plan of 7.6); VMware's "moved or copied"
(`restore_var`, the identity). FIT and Concordion (ADR-0076) belong to step 3.

## What the inventory shows

- The value is where the user's decisions are: the mirror (D9: `send`, `savepoint`, `snapshot`), the disk (D5, D6),
  the exclusions (D4) and the restore by the list (ADR-0042, ADR-0057, ADR-0061, ADR-0063). Most of their own parts
  are the decision itself; what they do is mostly a tool of the image (btrbk, cryptsetup, rpm-ostree, `btrfs
  send/receive`).
- What is written instead of a tool lies in the comparison of trees (`fstree`, `compare`), the edits of TOML
  (`config_edit`) and the questions to btrfs (`parsers`, `context`): the same places the draft of one axis found,
  now with python-btrfs and `findmnt --verify` added by the search.
