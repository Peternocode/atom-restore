### E.23 The list of differences (M13)

The rules by which a restored system differs from the one backed up, with their reasons (ADR-0042). The list is the
rules, not every case (ADR-0057): a restore shows the whole difference it finds, each line under the rule that
explains it, and a line that no rule explains as not explained. `send` writes it into every bundle as
`differences.json` (5.4); module `differences`.

**The rules of the program.** One table in the code (`differences.PROGRAM_RULES`), compared with this one by
`tests/test_differences.py`; the patterns live in the code only. `etc` patterns are matched against the path relative
to `/etc`, `var` patterns against the path inside the subvolume `var`. Step B6 does not transfer an entry of `/etc`
that a rule of `etc` holds (7.6); step B7 never takes a directory of `var` that a rule of `var` holds (7.5). A rule
with `unless: same machine` holds unless the identity of the backed-up computer is kept (7.4, ADR-0061). Where a rule
comes from: the groups of 7.6 and 7.5 before M13 (E.7, the recorded diff), and the observation of three
installations (E.20): `compiled from the image` (`udev/hwdb.bin` differed between two images; `dconf/db/distro` is
compiled the same way, E.7, and was not seen to differ), `the subscriptions of the print server`, and the rules of
`var` from `the record of the installation` on.

| What | Name | Reason | Unless | When |
|---|---|---|---|---|
| etc | accounts | merged by name, not copied: the image's accounts keep the numbers of this system |  |  |
| etc | install- or machine-bound | they name this installation or its hardware, or the system generates them |  |  |
| etc | image bookkeeping | restored, they would misreport the installed image |  |  |
| etc | policy store | the compiled SELinux policy of the image |  |  |
| etc | runtime state tied to numeric ids | runtime state of systemd that names numeric ids |  |  |
| etc | smartsnap's own generated files | step C4 writes them again, with the binary they start and the new key |  |  |
| etc | compiled from the image | compiled from files of the image; the new image's own is the current one |  |  |
| etc | the subscriptions of the print server | the print server writes them for the sessions of this installation |  |  |
| etc | the identity of the computer | they name this computer to the journal, the network and ssh clients | same machine |  |
| etc | written by both systems | the new system wrote its own; the person can take the backup's |  | both systems changed it |
| etc | the defaults of the image | the old system did not change them; the new image brings its own version |  | the old system did not change it |
| etc | changed by the new system only | the restore writes what the old system changed and removes nothing |  | only the new system changed it |
| var | the state of the image's updater | it describes the deployments of this installation |  |  |
| var | the state of systemd | it belongs to this installation |  |  |
| var | links into the image and /etc | symlinks to /usr/share/rpm and /etc/selinux (3.2) |  |  |
| var | caches and temporary files | nothing in them is the person's |  |  |
| var | another subvolume | the mount point of the subvolume home, restored by phase B |  |  |
| var | the record of the installation | the installer's log and answers of the new installation |  |  |
| var | the home of the login screen | the login screen writes it itself |  |  |
| var | network leases | the DHCP server gives new ones |  |  |
| var | the identity of the network | it derives this computer's stable addresses | same machine |  |
| var | the drift of the clock | it is measured on this computer's clock | same machine |  |
| var | the checksum of authselect | it checks the files authselect wrote into /etc, which follow the image |  |  |
| var | the pairings of this computer's hardware | Bluetooth pairings, fingerprints and Thunderbolt devices belong to its adapters and readers | same machine |  |
| kargs | the arguments of this installation | they name the disks, the deployment and the boot files of this installation |  |  |

How these rules are checked against fresh installations, and how the restore comes to use them for the whole of
`/etc` and `var`: M13 (10.5).

**The rows of the bundle.** After the rules of the program, one row per nested subvolume of `subvolumes.json`
(E.2): `by` is `user` when an `[[exclude]]` of `config.toml` names it (5.7), and `system` otherwise (a subvolume
another program made, such as `var/lib/machines`; a snapshot does not descend into it, 3.1).

`differences.json`, sorted keys, two spaces of indent:

```json
{"rules": [
  {"what": "etc", "name": "accounts", "paths": ["passwd", "group", "…"],
   "attributes": ["content", "mode", "owner", "xattrs"], "kind": "not transferred", "by": "program",
   "reason": "merged by name, not copied: …", "unless": null, "when": null, "size": null},
  {"what": "subvolume", "subvolume": "home", "name": "/var/home/pedro/.cache", "paths": ["pedro/.cache"],
   "attributes": ["content", "mode", "owner", "xattrs"], "kind": "not transferred", "by": "user",
   "reason": "excluded by the person (5.7)", "unless": null, "when": null, "size": null}
]}
```

- `what`: `etc`, `var`, `kargs` (the patterns are the keys of kernel arguments, A5 compares by key) or `subvolume`
  (10.5 step 1 also names `account` and `image`, which come with step 4).
- `paths`: patterns relative to the tree `what` names; for `subvolume`, the path inside `subvolume`, and `name` is the
  path on the running system.
- `attributes`: what of the paths the rule concerns: all four for `etc`, `var` and `subvolume`, `value` for `kargs`.
- `kind`: `not transferred`; the noise of step 5 will be `noise`.
- `by`: `program`, `user` or `system`.
- `when`: a condition the restore decides from both systems rather than from the path, or `null`; its `paths` are
  `["*"]`. `both systems changed it` holds for an entry that the `config-diff` of the backup and that of the fresh
  system both mark `A` or `M` and whose files differ (ADR-0065); `the old system did not change it` for an entry the
  backup's `config-diff` does not name (the old image's default, ADR-0062); `only the new system changed it` for one
  only the fresh `config-diff` names. The last two transfer nothing B6 would have transferred: they name what the
  whole difference shows (7.8, ADR-0071).
- `unless`: a condition under which the rule does not hold, or `null`: `same machine` is the answer of the
  identity of the computer, by default `restore_var.same_machine` (7.4, ADR-0061).
- `size`: bytes, measured by `capture` (`differences.measure`, ADR-0070) for each rule of `var` (the paths its
  patterns find in the live `/var`, but not the mount point of another subvolume) and each nested subvolume, as
  `du -sx` counts them (`fstree.allocated`: allocated blocks, a hard link once, not below another device); `null`
  for the rules of `/etc` and of the kernel arguments, which hold small files and values.

**Shown where only the backup exists** (10.5 step 4, ADR-0070). `differences.lines` writes the rows as people read
them: a heading per group (excluded by the person; subvolumes of other programs; `/var`, `/etc` and the kernel
arguments, where the new system's own is kept), under it a row per line with its size where measured, the largest
first (as dust and `du | sort -h`), the first paths of each rule, and the condition of a rule with `unless` ("the
backup's if you keep its identity"); with the reasons, each under its row. It is the last section of README.txt on
the disk, with the reasons (E.22), where `send` also copies the file itself (`smartsnap/differences.json`, E.16); the
plan of `install` without them (E.11); and `smartsnap differences` (section 8) prints it from the last capture, with
`--json` the file.

Until the end of M13 the bundle that carries this file is compared with format 1 only in part (ADR-0059).
