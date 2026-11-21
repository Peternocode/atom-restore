## 8. Command-line contract

```
smartsnap install [--enable-timers] [--yes]
smartsnap disk enroll <device> [--name NAME] [--passphrase-file FILE] | disk adopt <device> | disk list
smartsnap exclude add <path> [--nocow] [--keep-old] [--yes] | exclude list
smartsnap capture
smartsnap savepoint create [<label>] | savepoint list | savepoint remove <name>
smartsnap send [--if-connected]
smartsnap check
smartsnap status [--json]
smartsnap list [--backup-root DIR] [--json]
smartsnap restore path <path> [--date D] [--from local|target] [--to DIR] [--backup-root DIR]
smartsnap restore system --backup-root DIR [--date D] [--etc-take PATH]... [--etc-keep PATH]... [--dry-run]
```

`disk adopt` registers an already formatted smartsnap disk on a new installation (step C4).

`restore system --etc-take` and `--etc-keep` switch one file of the `/etc` plan (7.6, path relative to `/etc`, repeatable); the switches are kept in the restore's state, so a run after a declined plan or after a crash keeps them (decided 2026-11-21, user).

`send --if-connected` is what the timer runs (5.5): no enrolled disk connected is success, not exit 3. `snapshot` and `space` were removed with D9: a snapshot is taken by `send` or by `savepoint create`, and there is no history budget to analyse.

Exit codes: `0` success; `1` operation failed; `2` usage error; `3` precondition not met (unsupported layout, not root, disk absent); `4` user declined a confirmation; `5` verification after a step failed, system left in the documented intermediate state.

Implementation constraints:

- Delivered as one executable file, standard library only, Python 3.9 or newer (the image has 3.14 [host]; older systems matter for `list` and `restore path`). The source is a package in `src/smartsnap/`; the delivered file is a zipapp built from it by `tools/build.py` (decided 2026-11-15, see E.10).
- All external commands go through one runner that logs the command line, supports dry-run, and never uses a shell.
- No command besides `disk enroll` can format anything; no command deletes a subvolume, with one exception: `savepoint remove` deletes the savepoint it names, after a confirmation (5.9, Q19). The other deletions are those of btrbk's retention inside `send` (5.3).

---

