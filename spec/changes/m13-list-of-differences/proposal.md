# M13: the restored system is the old one, except one list of rules

The folder of one change (ADR-0048, experiment H3; its layout ADR-0058). The spec outside this folder says what is
true now; this folder says what M13 will make true, and how far it has got.

## Why

D3 restores onto a fresh installation by lists that are not named where the person looks (7.5, 7.6), and does not
restore the accounts. The user decided (ADR-0042) that the restored system is the old one, except a list of rules,
each with its reason; how the rules are found and checked is ADR-0043; the restore shows the whole difference as the
system gives it, each line under its rule or as not explained (ADR-0057).

## What changes

- A new file of the bundle, `differences.json`, written by every `send`: the rules (E.2, a new note E.23).
- The restore of `/etc`, `var` and the accounts by the rules, in place of the groups of 7.6, the table of 7.5 and
  "keep the new file" (7, E.21); the local changes of SELinux by `semanage`.
- The rules shown where only the backup exists (the README of the disk E.22, `install` E.11, a new command 8); the
  whole difference shown by `restore system` before the first question and after the restore (7, E.21).
- A new named test T-diff (9.2, E.20) and the checks that the restored system works (E.20).
- A new format of the bundle, recorded once at the end (E.2, ADR-0059); until then no build of M13 on the host.

## What does not change

The backup itself (btrbk, LUKS, `send`, savepoints), `restore path`, the restore of `home` (B1 to B5), the layout of
the disk and its marker, and the reading of format 1 (an old disk stays readable).

## Status

Planned; the steps and their state are in `tasks.md`. M12 starts when M13 is done.
