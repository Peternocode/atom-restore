---
id: ADR-0094
type: decision
status: accepted
decision-makers: [user]
tags: [cli, notify]
revisit-when: a notification is seen on a desktop after a real failure
---

# ADR-0094: A failure is named in words, and its body is the program's own lines of that run

## Context and Problem Statement

M16 step 3 (10.8, E.13). A failed unit started `notify`, which sent the title "atom-restore: atom-restore-send.service
failed" and the last 6 of 12 lines of `journalctl -u <unit> -o cat`. Seen in the VM on 2026-12-01 (a failed run of
`atom-restore check` under `systemd-run`): the last three lines of the unit are systemd's own ("Main process exited,
code=exited, status=3/NOTIMPLEMENTED", "Failed with result 'exit-code'", "Failed to start …"), so half of the body
was about systemd, and the person is told a unit name instead of what failed. The lines of the program carry the
identifier `atom-restore`, and `systemctl show -p InvocationID` still gives the id of the failed run after the
failure.

## Decision Outcome

Proposed (2026-12-01, the assistant, M16 step 3); accepted by the user on 2026-12-12 ("да").

- **The title says what failed, in words**: `atom-restore-send.service` "atom-restore: the backup failed",
  `atom-restore-check.service` "atom-restore: the backups need attention" (`check` fails when it finds a problem, E.13);
  another unit "atom-restore: <unit> failed". The prefix `atom-restore:` stays: the program has no desktop entry or icon,
  and whether a desktop shows the `--app-name` varies.
- **The body is the program's own lines of the failed run**: `journalctl _SYSTEMD_INVOCATION_ID=<id> -t atom-restore`,
  the last 6, then "Details: journalctl -u <unit>", at most 600 characters in all; without an id, the program's last
  lines of the unit (`-u <unit> -n 12 -t atom-restore`). The lines of `check` already say what to do (E.13).
- Unchanged: urgency `critical` for a failure; the notification of a success (E.16); the same text in the journal.

### Consequences

- The body no longer ends with systemd's lines; a person reads what the program said and where to look further.
- One more command, `systemctl show`, which the program already needs (E.5).

### Confirmation

`tests/test_notify.py`: the query by invocation and identifier, the query without an id, the titles, the body with
its pointer and its bound. The facts of systemd (the identifier, the id kept after the failure) were seen in the VM
on 2026-12-01; no VM test fires an `OnFailure=` yet (T-notify was checked on the host, E.13).

## Prior art

- **GNOME HIG, notifications and writing style** ([notifications](https://developer.gnome.org/hig/patterns/feedback/notifications.html),
  [writing style](https://developer.gnome.org/hig/guidelines/writing-style.html)): notifications are for a person
  working in other apps; text easy to understand and quick to read; critical information should not rely on a
  notification alone. Taken: a title in words; the journal keeps the same text.
- **Déjà Dup** (its bug reports on Launchpad): the title "Backup Failed" and the cause as the body; a body that was a
  Python traceback was reported as too technical ([#811516](https://bugs.qastaging.launchpad.net/deja-dup/+bug/811516)).
  Taken: the title names the failure, the body the program's sentences, not systemd's.
- **freedesktop.org Desktop Notifications** ([1.3](https://specifications.freedesktop.org/notification/latest/)):
  a summary and a body; servers differ in what they show and keep. Taken: a short summary, a bounded body.
- **systemd** (`SyslogIdentifier=` defaults to the name of the executed program; `_SYSTEMD_INVOCATION_ID` is a field
  of each line of a run): the lines of one run of a unit, without its own. Taken: the query.
