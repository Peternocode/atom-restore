# M17 step 1: the source of each module (draft of one axis, superseded by the two axes of step 0)

A draft of the assistant (2026-11-29), for the user to decide on; its form is decided by step 2. One source per
module, the main one; what the module also uses is in the note. A prior art marked "to check" is named from
knowledge and is not yet searched or cited in a record (ADR-0067 asks for that).

- **core**: a decision of the user (a D of 1.2 or a record with `decision-makers: [user]`).
- **dependency**: a tool of the image or the standard library does the work; the module calls it.
- **prior art**: written after a model, named in a record (or "to check").
- **own**: no model; why.

| Module | Source | Of what | Note, candidate |
|---|---|---|---|
| `send` | core | D9 (the mirror), D1 | btrbk does the transfer |
| `savepoint` | core | D9, 5.9 | btrbk keeps them |
| `snapshot` | dependency | btrbk (D1) | capture, then btrbk on one group |
| `capture` | core | D3, 5.4 (what the bundle holds) | tar, `ostree admin config-diff`, rpm-ostree, `semanage export`, flatpak; the replacement of the bundle directory: prior art to check (write beside, rename) |
| `differences` | core | ADR-0042, ADR-0057 (the list) | its text: ADR-0070 |
| `compare` | core | ADR-0057 (the whole difference) | prior art ADR-0071; candidate: `rsync -n -a -HAX --itemize-changes` for `var` (rsync is in the image) |
| `restore_system` | core | 7, ADR-0042, ADR-0066 | |
| `restore_os` | core | 7.3 | rpm-ostree rebase, kargs |
| `restore_etc` | core | ADR-0062, ADR-0065 | `config-diff`, tar |
| `restore_var` | core | ADR-0063 | `btrfs send/receive`, `cp --reflink` |
| `restore_accounts` | core | ADR-0063 | merging by name: prior art to check (Migration Assistant asks on a clash of names) |
| `restore_selinux` | dependency | `semanage export/import` | |
| `restore_after` | core | 7.7 | `restorecon`, flatpak |
| `restore_disk` | dependency | `cryptsetup open --readonly` | |
| `restore_path` | core | D7, D8 | `cp --reflink` |
| `exclude` | core | D4 (a nested subvolume excludes) | the steps (copy, exchange, verify): prior art to check (the btrfs recipe of turning a directory into a subvolume) |
| `disk` | core | D5, D6 | cryptsetup, mkfs.btrfs; the typed phrase: prior art to check (GitHub's "type the name") |
| `target` | core | D5, D6, 4.2 | the marker on the disk: own |
| `preflight` | core | 2.3 (the supported layout) | |
| `install` | prior art | to check: plan, then apply (terraform `plan`/`apply`), idempotent steps | |
| `ui` | prior art | section 8: clig.dev, GNU, apt, dnf, pacman, Anaconda, Calamares (checked 2026-11-22), not in a record | |
| `text` | prior art | ADR-0069 | |
| `cli` | dependency | argparse | the help: prior art of section 8 (clig.dev, git, gh, cargo), not in a record |
| `blockdev` | dependency | `lsblk --json` | |
| `notify` | dependency | `notify-send`, `OnFailure=` of systemd | |
| `lock` | dependency | `fcntl.flock` | prior art to check: flock(1) |
| `files` | prior art | to check: write a temporary file, fsync, rename, fsync the directory | |
| `bundle` | prior art | to check: a manifest of sha256 sums, as BagIt (RFC 8493) or `sha256sum -c` | |
| `state` | own | the shape of `state.json`; a damaged file set aside | prior art to check |
| `progress` | own | steps planned, applied, verified, skipped when done | prior art to check: idempotent tasks (Ansible "ok/changed"), the jobs of Calamares |
| `fstree` | own | comparing two trees, the size of a tree | candidates: `rsync -n -a -HAX --itemize-changes`, `du -sxB1` |
| `config_edit` | own | appends and inserts into the person's TOML, never rewrites | candidate: tomlkit (pure Python, keeps comments and order; packed by 4.3) |
| `config` | own | the model and its validation | `tomllib` reads; the validation by hand: prior art to check |
| `parsers` | own | the text output of tools without a machine format (btrbk, `config-diff`, `lsattr`, …) | JSON where a tool has it (`lsblk`, `findmnt`, rpm-ostree) |
| `snapshots` | own | finding and choosing a snapshot by date | |
| `status` | own | the report of the last runs | |
| `check` | own | the limits of 5.6 in sentences | `OnFailure=` sends them |
| `render` | own | the text of the generated files | the header "Generated … do not edit": prior art to check |
| `runner` | own | the one place that starts commands, with the dry run and the log | prior art to check (plumbum, `sh`) |
| `context` | own | the host with an injectable root, the clock | |
| `errors` | own | the exit codes 0 to 5 of section 8 | prior art to check: sysexits.h (not taken) |

**Counts** (41 modules, `__init__` and `__main__` left out): core 16, dependency 7, prior art 5, own 13 (of which 2 with a candidate dependency).

**What the draft shows.**
- The value is where the user's decisions are: the mirror and the list of differences, and the restore built on them
  (16 modules). The tools they stand on are named.
- Fourteen modules name a model from knowledge that waits for a search ("to check"); three behaviours checked earlier (`ui`,
  `cli`, the help) have no record.
- Two pieces of own code have a tool or a package that does the same: `fstree` (rsync, du) and `config_edit`
  (tomlkit). The comparison of `var` in `compare` is the same candidate as `fstree`.
- The rest of own is the glue of the project (`context`, `runner`, `errors`, `status`, `check`, `snapshots`) and the
  parsers of text without a machine format; a search may find models for some of them, not dependencies.
