---
id: ADR-0064
type: decision
status: accepted
decision-makers: [user]
tags: [restore, cli]
amended_by: [ADR-0065, ADR-0089]
---

# ADR-0064: The choices of step 3 of M13: the identity, the rules, the accounts, `var`, SELinux

## Context and Problem Statement

Step 3 of M13 restores by the list of differences (ADR-0042, ADR-0062): `/etc` by the `config-diff` of the backup,
the accounts merged, `var` received whole (ADR-0063), the local changes of SELinux, and the rest of the inventory of
`spec/changes/m13-list-of-differences/tasks.md`. The assistant made the choices below while working unattended; the
user accepted them whole on 2026-11-29 ("принимаю ADR-0064 целиком"). The text is the state after ADR-0065 (rewritten 2026-11-29): a file of `/etc` written by
both systems stays the fresh one.

## Decision Outcome

1. **The question of the identity** (ADR-0061). Its own item of the template of section 8, asked once before B6 and
   stored (`identity` in the state), not an item of the table of B6: its answer decides the rules of both B6 and B7,
   and the table of B6 can be empty. A template of one item and not a yes/no question, because section 8 gives every
   yes/no question the default no, and this default can be either answer. `--identity backup|new` answers it and it
   is then not asked, as `--reboot` answers its question; the flag applies over a stored answer until B6 is done, as
   the other flags of the template do. The wording is checked against clig.dev in step 4.
2. **What the answer covers.** Every rule with `unless: same machine`: in `/etc` the rule `the identity of the
   computer` (`machine-id`, `hostname`, the ssh host keys; `machine-id` and `hostname` were in `install- or
   machine-bound`); in `var` the secret of NetworkManager, the drift of the clock, and `the pairings of this
   computer's hardware` (`lib/bluetooth`, `lib/fprint`, `lib/boltd`). When the identity is kept, these are taken
   although both systems wrote them (ADR-0065). Kept on another computer (the old one gone for good), the pairings
   come too, useless with other adapters but harmless.
3. **The rules added to E.23** from the observation of step 2 (E.20) and the recorded diff (E.7): in `etc`,
   `compiled from the image` (`udev/hwdb.bin`, seen to differ between two images; `dconf/db/distro`, compiled the
   same way, not seen to differ) and `the subscriptions of the print server` (`cups/subscriptions.conf*`, seen to
   differ between installations); in `var`, `the checksum of authselect` (`lib/authselect`, seen to differ between
   two images); in `kargs`, `the arguments of this installation` (the keys A5 never adds: `root`, `ostree`,
   `rd.luks.*`, `resume`, …; until then a table of `restore_os`). The other entries the fresh system writes
   (`authselect`, `tuned`, `audit.rules`, `default.target`, `locale.conf`, …) are left to the rule `written by both
   systems` (ADR-0065).
4. **The plan of B6.** The reasons: "the old system changed it" (not in the fresh diff), "the old system changed the
   image's default" (not in the fresh diff, the fresh file is another), "written by both systems; this system's is
   kept", "the identity of the backup is kept", "the same on both systems" (skipped, not numbered). Every taken or
   kept file is numbered and can be switched.
5. **The comparison of NetworkManager profiles** that ignored `connection.uuid` and `connection.timestamp` is gone: a
   profile in both diffs is kept by the rule of ADR-0065 whatever differs, and one only in the old diff is taken with
   its old id.
6. **The entries `D`** (ADR-0062: shown, not carried out by default): an entry this system has is an item of the
   template, `keep`; switched to `delete`, the file moves beside itself as `<name>.before-restore.<time>` (`mv -T`),
   nothing is removed. The plan warns that a deleted file may be one the new image needs (`nsswitch.conf`, E.20).
7. **The image's defaults.** `send` records the sha256 of `/usr/etc/<path>` of every entry `M`
   (`usr-etc-sums.json`, a file of M13, ADR-0059); B6 flags "overrides the default of the newer image" only where the
   running image's default differs from it. A bundle without the sums flags as before (the versions differ).
8. **The accounts** (part b; the backup's password is the user's answer, ADR-0063): the backup's line of `shadow` is
   taken for every user but root, whose line stays this system's (the installer decides whether root is locked); a
   person is a user from uid 1000 on (`UID_MIN`), named in the plan when the password changes; an image group the
   person joined (a line of the backup's `/etc/group` that this system has in `/usr/lib/group`) moves to
   `/etc/group` with this system's number; a number taken here by another name, or an overlapping range of
   `subuid`/`subgid`, stops the run before anything is written, rather than renumbering (renumbering would change
   the owners in `home`).
9. **`var`** (part c; received whole, ADR-0063). B7 has no template, since nothing is left to choose from a list: its
   plan (the size, the rows by rule, the paths kept, the accounts) is confirmed with `Do this?`; `--var-keep PATH`
   keeps this system's version of a path; `--var-take` is gone. A file owned by an account this system lacks (one of
   the old image) keeps its number instead of stopping the run, and the plan names the account; a later account of
   that number would own it. C1 relabels the whole `var` (`restorecon -R -x /var`); C2 installs nothing when the
   backup's `lib/flatpak` came. The cost: every VM test of a restore writes the 7.2 GB of `lib/flatpak`. Taking `var`
   whole is where the backup can most harm the receiving system (ADR-0066); M15 brings the way back.
10. **SELinux** (part d). `send` records `semanage export` (`selinux-local.txt`); B6 imports the lines this system
    lacks and leaves out the `-D` lines, so the fresh system's own local changes stay (the base VM image has three
    booleans and `permissive bootupd_t` of its own). The person's own policy modules (`semodule -i`) are not covered.
11. **One place for the rules.** The account files are one tuple of `differences`, the path of the disk keys that
    `etc.tar` leaves out comes from the rule that names it, and a test of the architecture fails on a literal of three
    or more patterns of the rules outside `differences`.

### Confirmation

`tests/test_restore_etc.py`, `tests/test_restore_system.py` (`IdentityTests`), `tests/test_restore_var.py`,
`tests/test_restore_accounts.py`, `tests/test_restore_selinux.py`, `tests/test_differences.py`,
`tests/test_architecture.py`; the VM tests of step 7 (`test_restore`: the identity kept on the same hardware;
`test_other_machine`: new).

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: core; how: own (needs its own).
- ADR-0042.

## More Information

ADR-0042, ADR-0057, ADR-0059, ADR-0061, ADR-0062, ADR-0063, ADR-0065, ADR-0066, 7.4–7.7, E.2, E.20, E.23, section 8.
