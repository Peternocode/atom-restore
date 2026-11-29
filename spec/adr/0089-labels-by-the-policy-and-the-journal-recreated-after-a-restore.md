---
id: ADR-0089
type: decision
status: accepted
decision-makers: [user]
tags: [restore, testing]
amends: [ADR-0064]
---

# ADR-0089: After a restore, labels are the policy's and the journal is a new file

## Context and Problem Statement

The first runs of T-diff (M13 step 5, 2026-11-30) left two kinds of difference that nothing described. The relabel of
C1 (`restorecon -R -x /var`, ADR-0064 point 9) and of `/etc` after B6 (7.6) replaced labels that the backup and the
fresh system both had: `flatpak_home_t` on `/var/roothome/.local/share/flatpak` became `data_home_t`,
`config_home_t` on `/var/roothome/.cache/dconf` became `cache_home_t`, `etc_runtime_t` on
`/etc/foomatic/hashes.d/hashes.foomatic-opt-update` became `etc_t`. Elsewhere it replaced labels that were wrong in
the backup (`user_tmp_t` on objects of the Flatpak repository). And the journal, `system.journal` of the backup,
was a new file after the restore, with another creation time and ACL.

Why, as found: SELinux labels a file in two ways. When a program creates it, a rule of the policy gives the type
(a type transition by the creating process and, for some, the file's name); `restorecon` gives the type that the
file contexts of the policy name for the path (`matchpathcon`), and only a customizable type is left alone without
`-F`. The two can disagree: on Bazzite the file contexts of the people's homes (`file_contexts.homedirs`) have
`/var/home/[^/]+/\.local/share/flatpak` as `flatpak_home_t` and `.cache/dconf` as `config_home_t`, but root's home
`/var/roothome` is not one of them, so its paths get the general types (checked with `matchpathcon` on the
development machine; the rules of transition were not listed, `sesearch` is not installed). A full relabel of a
Fedora system (`/.autorelabel`, `fixfiles`) does the same. journald renames a journal file it finds not closed
properly to `system@….journal~`, keeps it, and starts a new one; the backup's file comes from a snapshot of a
running system, so it is never closed. After the restore the old file was there as
`system@00066170cdfe9198-296a9a45a8317fe4.journal~`, with the same sha256 as the backup's `system.journal`.

## Decision Outcome

The user (2026-11-30): "ну системе наверно виднее, вряд ли от этого что то в теории может сломаться"; for the
journal, check that the old file is kept, then accept it ("скорее всего система права").

- C1 and the relabel of `/etc` stay as they are: a label after the restore is the one the policy gives the path.
- T-diff explains a difference of the label alone in `var` and `/etc` by these steps, only where the restored type
  is the one `matchpathcon` gives the path in the VM (`tdiff.RELABEL`, E.20); the type, because `restorecon`
  without `-F` sets only it and keeps the user of the context (`unconfined_u` on files a person's program made).
- The row of the noise for the journal covers its xattrs too, with the reason above.

### Consequences

- A label that a program set itself and the policy does not name for the path is lost by a restore, as by a full
  relabel; the program, if it checks it, sets it again. Not observed to break anything: the failed units after the
  restore are those of the fresh system (E.20).

### Confirmation

`tests/test_tdiff.py` (`test_a_relabel_explains_a_label_alone_and_only_the_policys`,
`test_every_step_of_the_restore_is_thought_over_for_t_diff`); the VM test `vmtests/test_restore.py` (T-diff).

## Prior art

- A full relabel of Fedora and RHEL (`/.autorelabel`, `fixfiles relabel`): every file gets the label of the file
  contexts, whatever a program gave it. Taken: the same outcome after a restore.
- `restorecon(8)`: customizable types are kept without `-F`. Taken as it is (C1 does not pass `-F`).
- journald: a journal file not closed properly is renamed `….journal~` and kept, `journalctl` still reads it.
  Taken: the backup's journal is not lost, only renamed.

## More Information

7.6, 7.7, E.20, E.21; ADR-0043, ADR-0064, ADR-0088. Sources: the Red Hat SELinux guide, chapter on labeling files
(`restorecon`, customizable types); the manual page of `restorecon(8)`; reports of journald's message "corrupted or
uncleanly shut down, renaming and replacing" (Arch, CentOS lists).
