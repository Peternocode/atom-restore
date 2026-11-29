### E.3 Configuration

- `config.json` (ADR-0083) is read with `json`, so the whole program runs on Python 3.9 (D8); `list` and `restore path` read it only to find the pool of the local snapshots, and never with `--backup-root` (E.17). Its field `format` is 1; a file without it or with another number is refused (exit 1), with no migration, and no TOML of an earlier version is read.
- Unknown keys, in any table, are an error (exit 1). A missing file means defaults.
- **Validated when loaded** (`validate_config`, called by `config_from_dict`), so every command gets a checked configuration, and an invalid file stops any command with exit 1 before it does anything. Checked: the type of every key (taken from the field annotations; `true` is not accepted as a number), plain names for `snapshot_dir`, subvolumes and target names (not `.` or `..`), `pool` an absolute plain path without `.` or `..` components, `user` a user name, retention like `24h 14d 4w`, UUIDs, numbers not negative, target names unique, exclusion paths absolute. The renderers check again, because tests and `install` may build a `Config` in code. All problems are reported together.
- The lists `target` and `exclude` map to `targets` and `excludes`.
- **Written** only by commands, through the model (`save_config`, `update_config`, E.10): validated as a reader validates it, then written whole and atomically by `store` (4.3).

