---
id: ADR-0136
type: decision
status: accepted
decision-makers: [user]
tags: [restore, steam, exclude]
revisit-when: Steam keeps the list of installed games somewhere other than `appmanifest_*.acf`; or a person wants the manifests back to let Steam verify the games
---

# ADR-0136: The Steam manifests of excluded games are dropped at the restore

## Context and Problem Statement

Q47 (2026-12-09, the user, after the real restore): `steamapps/common` is excluded from the backup (5.7), but the
`appmanifest_*.acf` files of `steamapps/` are in it and were restored, so Steam listed the games as installed with no
files. Three ways were open: leave the manifests out of the backup, drop them at the restore, or tell the person.

## Decision Outcome

Decided by the user on 2026-12-13 ("1.б" at the question of the AFK queue): drop them at the restore. B4 (the excluded
subvolumes recreated empty) also removes `appmanifest_*.acf` from the `steamapps` directory beside every excluded
`steamapps/common`, in the writable copy `home.restored` only; the backup is not changed, and the plan of B4 says so
before the question. The wording and the form are the assistant's.

### Consequences

- Good: Steam lists no game it cannot start; it finds the library empty and the person installs what they want again.
- Bad: a game whose files the person copied back by hand before Steam is run is not known to Steam until it is
  verified again by Steam itself.

### Confirmation

`tests/test_restore_system.py` (the files found by their name beside an excluded `common` and nothing else; B4 drops
them in the copy, leaves `libraryfolders.vdf` and the backup alone).

## What it assumes of the system

That Steam lists installed games by the `appmanifest_<id>.acf` files of `steamapps/` (seen in the real restore of
2026-12-09 reported as Q47). Not checked on a VM: no Steam in the images.

## Prior art

Steam itself recreates the manifest on "verify integrity" and when a game is installed from a library folder; deleting
a manifest is the way the community resets one game's entry. Taken: removing only the manifests, leaving the library
folders file. Not taken: filtering the backup (the backup stays whole and its reading code unchanged, 3.4).
