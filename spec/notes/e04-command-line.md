### E.4 Command line

- `-v` and `--dry-run` are accepted before and after the command and subcommand; `--config PATH` only before. `capture` has a hidden `--bundle-dir DIR` for tests.
- Commands that are not implemented yet run their preflight (where section 2.3 requires it), print "not implemented yet (milestone Mx)" and exit 3.
- Each command has one of three profiles in `cli.py`, which says what `main` does before the handler runs: **reads** (preflight, config; `disk list`, `exclude list`, `check`, `status`, `savepoint list`), **changes** (preflight, config, the lock of E.10; `install`, `disk enroll`, `disk adopt`, `exclude add`, `capture`, `savepoint remove`, `restore system`; `send` and `savepoint create` also wait for the lock, E.12, E.16, E.18; `snapshot` and `space` were removed with D9), **portable** (none of these: `list`, `restore path`, which get `ctx.cfg = None`). Decided in M3 (E.17): the local snapshots need the pool path, so these two commands read `config.toml` themselves, and only when they look at the local pool. A command that needs another combination gets its own profile.
- The process itself is started in one method, `Runner._spawn`; it is the only one a test double replaces (E.15).
- The runner (`Runner.run`) takes an argument list only (a string is a `TypeError`), starts no shell, sets `LC_ALL=C`, gives no stdin to the child, and skips commands marked `mutating=True` in dry-run mode. A missing command and a timeout are reported as `Failure`.

