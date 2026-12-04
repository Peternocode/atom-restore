### E.13 `notify` and `check` (M2, step 5)

**`notify --unit U`** (module `notify.py`, hidden). Started by `OnFailure=atom-restore-notify@%n.service` (E.8). It prints a title that says what failed (`atom-restore: the backup failed` for `atom-restore-send.service`, `atom-restore: the backups need attention` for `atom-restore-check.service`, `atom-restore: <unit> failed` for another) and the program's own lines of the failed run (`journalctl _SYSTEMD_INVOCATION_ID=<id> -t atom-restore --no-pager -o cat`, the id from `systemctl show -p InvocationID --value U`; without an id `-u U -n 12 -t atom-restore`; the last 6 lines, then `Details: journalctl -u U`, at most 600 characters; without log lines a pointer to the `journalctl` command) to the journal, then hands the same to the desktop (M16, ADR-0094: systemd's own lines about the unit were half of the body). It always exits 0: a failed notification must not fail the unit in turn. The unit name is checked (`[A-Za-z0-9_.@:-]+`). **Profile `NOTIFY`: no preflight, no lock, no configuration loaded in advance.** It is what tells the person that something failed, so it must not depend on anything that may be the failure (a broken layout, a damaged config). It reads the configuration itself; a missing or invalid one costs the desktop notification and only that.

**Delivery** (`notify_user`, shared with later commands such as `send`): through the session bus of the configured user, `runuser -u <user> -- env DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/<uid>/bus notify-send --app-name=atom-restore --urgency=<u> -- <title> <body>`. The `--` makes text that looks like an option stay text. No session (`/run/user/<uid>/bus` missing), an unknown user, a missing tool or a refusal are logged and mean "not delivered", never an error. Whether `runuser` and the bus work from a root process under SELinux was **T-notify [test]**: the unit tests use a fake runner, so it was checked on the host by running `sudo atom-restore notify --unit atom-restore-snapshot.service`; **confirmed 2026-11-15, the notification appeared on the desktop** (run from a root shell via sudo; from a system service started by systemd it is confirmed once an `OnFailure=` actually fires).

**`check`** (module `check.py`, profile "reads", `atom-restore-check.timer`). Problems it reports, each as one sentence:

| Problem | Source |
|---|---|
| `atom-restore-send.timer` is not enabled (a disk that stays plugged in is not backed up, Q17). Until D9 (M3.5) this row named `atom-restore-snapshot.timer`, and two more rows judged the age and the last failure of the hourly local snapshot; a snapshot is now taken only by `send`, so its age is that of the backup, judged per disk | `systemctl is-enabled` |
| free space on the pool below `min_free_local_gib` | live `statvfs` |
| no backup disk enrolled (the snapshots exist only on this machine) | configuration |
| per enrolled disk: never backed up; last backup older than `max_backup_age_days`; fewer than `min_free_target_gib` free after the last backup | `targets.<luks-uuid>.last_success`, `.free_bytes` |
| a recorded exclusion that is missing or a plain directory again | `exclude.check_exclusions` |

**Decision: `check` exits 1 when it finds anything.** The unit then fails and `OnFailure=` starts `notify`, whose text is the last lines of the check's own output, that is, the sentences above. No separate notification path exists for `check`. The cost is that a standing problem (for example the missing disk) is reported every day; that is the intended reminder, and each problem line says what to do. Each disk is judged by its own entry in `state.json` (5.6): a fresh backup on one disk does not hide a stale one in the cabinet (test).

**On the first live run** (development machine, as a normal user, read-only) `check` reported exactly one problem: no backup disk enrolled.

**argparse note.** `add_parser(name, help=argparse.SUPPRESS)` does not hide a subcommand; Python 3.14 lists it as `==SUPPRESS==`. A hidden command is added without any `help` argument (`command(..., help=None)` in `cli.py`); a test checks that `notify` is absent from `--help`. `pool_usage` moved from `snapshot` to `context` (used by `snapshot` and `check`).

