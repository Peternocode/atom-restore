---
id: ADR-0083
type: decision
status: accepted
decision-makers: [user]
tags: [program, architecture, cli]
---

# ADR-0083: The configuration is an inner JSON file, changed only by commands

## Context and Problem Statement

ADR-0079 made the project's own data JSON and left `config.toml` open (Q31): today it is the person's file (E.10,
"Edits of `config.toml`"), smartsnap only appends tables and inserts missing keys, and `config_edit` keeps the text,
the comments and the layout. Reading the code (2026-11-29) found what that model costs:

- Of its keys, `install` writes `pool`, `snapshot_dir`, `subvolumes` and `user`, `disk enroll` and `disk remove` the
  `[[target]]` tables, `exclude add` the `[[exclude]]` tables. Only `[mirror]` and `[check]` are left to the editor.
- **A hand edit of `send_every` or `target_keep` does not take effect.** They are written into
  `smartsnap-send.timer` and `btrbk.conf` by `render_all`, which only `install` (`install.py`) writes to the system
  (`send` copies its output to the disk); `check` does not compare the generated files with the configuration. The
  old timer and the old retention run until `install` is run again, and nothing says so. A wrong value is found by
  the next run of a timer, not when it is written.
- Reading TOML needs `tomllib`, Python 3.11 (E.3), where the portable part is held to 3.9 (D8).

The user (2026-11-29): the formats are for the parser; "JSON вместо TOML (это ещё и снимает требование Python 3.11
для tomllib) вот такое мышление мне нравится"; the TOML of disks written before need not be read ("разработка, можем
позволить отказ от старой модели"). The whole file is configuration, the person's intent, whoever writes its bytes:
the `[[target]]` tables name the disks the person chose; what happened to them is in `state.json` (5.6).

## Decision Outcome

Proposed by the assistant and accepted by the user ("ADR-0083 да", 2026-11-29), closing Q31:

- `/etc/smartsnap/config.json` replaces `config.toml`: the same keys, written through the model of `config`
  (`Config` to a dict to the canonical JSON of ADR-0079) and read by `json` (Python 3.9, so E.3's 3.11 goes).
- Commands are the only writers: `install`, `disk enroll`, `disk remove`, `exclude add` as today, and a new
  **`smartsnap config set KEY VALUE`** for the keys no other command writes (`mirror.*`, `check.*`), with
  `smartsnap config` showing the values and their defaults. It validates the value, writes the file atomically,
  renders the generated files again (`btrbk.conf`, the timer) and reloads systemd, in one step, as the `*ctl` tools
  of systemd do. `config_edit` and its insertion of text go.
- No reader of `config.toml`: a disk written before this change has no `config.json`, and `restore system` refuses it
  as it refuses a disk without a configuration today (exit 3).

### Consequences

- Good: a change of the policy takes effect when it is made, or is refused when it is made.
- Good: one writer through the model, the fragile edit of text gone; the portable part reads the configuration on 3.9.
- Bad: the person no longer edits the file in an editor, and the comments of the template go; `config set --help`
  and `help` hold what they said.
- Bad: one more command of the profile "changes" (E.4), with its tests and its text in section 8.

### Confirmation

`tests/test_config.py::ConfigTests.test_written_through_the_model_with_every_key_and_read_back_the_same`,
`tests/test_settings.py::SetTests.test_the_value_is_recorded_and_the_timer_written_again_and_applied`,
`tests/test_architecture.py::Policies.test_each_policy_is_kept_outside_its_owners_and_exceptions` (step 6a of M13). The bare `smartsnap config`
is `config list`, so that `config` is a group like `disk` (section 8).

## Prior art

- **The `*ctl` tools of systemd** (`hostnamectl set-hostname`, `localectl set-keymap`, `timedatectl set-timezone`): a
  command writes a file in `/etc` and applies the change at once (from knowledge, to check). Taken: write and apply
  in one step.
- **`snapper set-config KEY=value`** (snapper-configs(5); SUSE's guide) and **`borg config section.name value`**
  (borg's manual, which warns that its config files "aren't versioned or backed up"): a command that sets one key.
  Taken: the form of the command; the man page of snapper does not say whether it keeps comments.
- **tailscaled's config file**, with `locked` to refuse `tailscale set`: a file and a command do not both own a key.
  Taken: here only commands write.
- **FHS 3.0**: `/etc` holds the static configuration that controls a program, `/var/lib` the data it changes as it
  runs; **ostree and bootc** merge `/etc` three ways at an upgrade and leave `/var` alone. Taken: the file stays in
  `/etc/smartsnap/`, and the state stays apart (5.6).
- **restic's `config`**: a JSON document whose `version` is checked first, and an unknown one stops the run. Taken:
  the field `format` of ADR-0079, refused when unknown, with no migration.

## More Information

ADR-0079, Q31, 4.3, 5.1, 5.2, D8, E.3, E.4, E.8, E.10, 10.9.
