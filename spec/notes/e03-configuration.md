### E.3 Configuration

- `config.toml` is read with `tomllib`, so reading it needs Python 3.11 or newer. The "Python 3.9" constraint of section 8 applies to `list` and `restore path`, which read the config only to find the pool of the local snapshots, and never with `--backup-root` (E.17).
- Unknown keys, in any table, are an error (exit 1). A missing file means defaults.
- **Validated when loaded** (`validate_config`, called by `config_from_dict`), so every command gets a checked configuration, and an invalid file stops any command with exit 1 before it does anything. Checked: the type of every key (taken from the field annotations; `true` is not accepted as a number), plain names for `snapshot_dir`, subvolumes and target names (not `.` or `..`), `pool` an absolute plain path without `.` or `..` components, `user` a user name, retention like `24h 14d 4w`, UUIDs, numbers not negative, target names unique, exclusion paths absolute. The renderers check again, because tests and `install` may build a `Config` in code. All problems are reported together.
- The TOML tables `[[target]]` and `[[exclude]]` map to `targets` and `excludes`.

