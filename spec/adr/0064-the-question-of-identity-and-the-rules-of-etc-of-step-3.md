---
id: ADR-0064
type: decision
status: proposed
decision-makers: []
tags: [restore, cli]
revisit-when: the user reads the choices below, or step 4 of M13 words the question
amended_by: [ADR-0065]
---

# ADR-0064: The question of the identity, and the rules of `/etc` that model A needs

## Context and Problem Statement

The first part of step 3 of M13 restores `/etc` by the `config-diff` of the backup (ADR-0062): every entry `A` or `M`
is taken unless a rule of the list holds. The comparison of 7.6 that kept the fresh file of an entry changed on both
systems is gone, and the identity of the computer became one question (ADR-0061). The assistant made the choices
below while working unattended; the user has not answered them.

## Decision Outcome

- **The question.** The identity is its own item of the template of section 8, asked once before B6 and stored
  (`identity` in the state), not an item of the table of B6: its answer decides the rules with `unless: same
  machine` of both B6 and B7, and a table of B6 can be empty. It is a template of one item and not a yes/no
  question, because section 8 gives every yes/no question the default no, and this default can be either answer.
  `--identity backup|new` answers it and it is then not asked, like `--reboot` answers its question; the flag
  applies over a stored answer until B6 is done, as the other flags of the template do.
- **What it covers.** Every rule with `unless: same machine`: `machine-id`, `hostname`, the ssh host keys (one rule
  of `etc`, `the identity of the computer`, which takes `machine-id` and `hostname` out of `install- or machine-bound`),
  the secret of NetworkManager, the drift of the clock, and the directories of the same machine of B7.
- **Two rules of `etc` added**, from the observation of step 2 (E.20) and the recorded diff (E.7): `compiled from the
  image` (`udev/hwdb.bin`, seen to differ between two images; `dconf/db/distro`, compiled the same way, not seen to
  differ) and `the subscriptions of the print server` (`cups/subscriptions.conf*`, seen to differ between
  installations; ADR-0062). The other entries the fresh system writes (`authselect`, `tuned`, `audit.rules`,
  `default.target`, `locale.conf`, …) did not differ between installations or images, so a restore skips them when
  equal and takes the backup's when the person changed them; no rule is made for them.
- **The accounts** (part b; the user chose the backup's password, ADR-0063): the backup's line of `shadow` is taken
  for every user but root, whose line stays this system's (the installer decides whether root is locked); a person is
  a user from uid 1000 on (`UID_MIN`), named in the plan when the password changes; an image group the person joined
  moves to `/etc/group` with this system's number; a number taken by another name, or an overlapping range of
  `subuid`/`subgid`, stops the run rather than renumbering.
- **`var`** (part c; received whole, ADR-0063): B7 has no template any more, since nothing is left to choose
  from a list; its plan is confirmed with `Do this?`, and `--var-keep PATH` keeps this system's version of a path
  (`--var-take` is gone). Two rules of `var` added from the observation (E.20): `the checksum of authselect`
  (`lib/authselect/checksum` differed between two images) and `the pairings of this computer's hardware`
  (`lib/bluetooth`, `lib/fprint`, `lib/boltd`, `unless: same machine`, the directories 7.5 offered on the same machine
  only). A file owned by an account this system lacks (one of the old image) keeps its number instead of stopping
  the run, and the plan names the account. C1 relabels the whole `var` (`restorecon -R -x /var`); C2 installs nothing
  when the backup's `lib/flatpak` came. The cost: every VM restore test now writes the 7.2 GB of `lib/flatpak`.
- **SELinux** (part d): `semanage export` at capture into `selinux-local.txt`; at the restore the lines this system
  lacks are imported and the `-D` lines are left out, so the fresh system's own local changes stay (recorded on the
  base VM image, it has three booleans and `permissive bootupd_t` of its own). Policy modules of the person's own are
  not covered.
- **The plan of B6**: every taken file is numbered and can be switched to `keep`; the reasons are "the old system
  changed it" (not on the fresh system), "this system has another" (with what differs), "the same on both systems"
  (skipped, not numbered).

### Confirmation

`tests/test_restore_etc.py`, `tests/test_restore_system.py` (`IdentityTests`), `tests/test_restore_var.py`; the VM
tests of step 7 (`test_restore`: the identity kept on the same hardware; `test_other_machine`: new).

## More Information

ADR-0042, ADR-0057, ADR-0061, ADR-0062, 7.4, 7.6, E.23, section 8.
