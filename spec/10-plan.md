## 10. Milestones

| # | Content | Status |
|---|---|---|
| M0 | Host facts by the user: nested subvolumes, `/etc/crypttab`, the pool in fstab, AmneziaVPN | done 2026-11-15 (Q1–Q3, appendix A) |
| M1 | Skeleton, command runner, preflight, `capture`, unit tests | done 2026-11-15 |
| M2 | `install`, `disk enroll`, the btrbk configuration, units, `send`, `check`, notifications, `exclude` | done 2026-11-16: T-plug, T-foreign and T-notify passed on the host (E.16) |
| M3 | `status`, `list`, `restore path` | done 2026-11-16: T-portable passed on the host (E.17) |
| M3.5 | The mirror (D9): one btrbk configuration, the snapshot inside `send`, its timer, savepoints | done 2026-11-21: T-mirror, T-savepoint and T-timer passed on the host (E.18) |
| M4 | VM harness | done 2026-11-21 (E.19) |
| M5 | `restore system` | done 2026-11-22: T-swap, T-chain, T-etc, T-var, T-ids, T-resume, T-full and T-other-machine passed in the VM (E.20, E.21) |
| M6 | README on the disk, a restore that continues by itself, one drill of level 3 | done 2026-11-23 (E.21, E.22); the user documentation waits until the architecture settles |
| M7 | Quality of the tests: coverage, mutation testing, the hook, fuzzing | done 2026-11-24 (E.15) |
| M8 | No network in a run | done 2026-11-26 (E.15, E.19, E.20) |
| M9 | Checks on the Fedora Atomic family: Kinoite recorded in the VM | done 2026-11-26 (E.6, E.19); found Q26 |
| M10 | Discipline by zones and a decision log | done 2026-11-26 (10.2); open for the user: ADR-0019, the golden files of format 1 once (ADR-0034), the `proposed` records |
| M11 | **The flagships** (ADR-0037): Bazzite, Silverblue and Kinoite supported, other images used with a warning. Steps in 10.3 | steps 1 and 3 (what does not wait) done 2026-11-26; step 4 decided (ADR-0039); steps 2 and 5 wait for Fedora's container images |
| M12 | **A real restore of the working machine** (decided 2026-11-26, user, ADR-0041): the user wipes the partitions of this system, installs Bazzite and restores it from the backup disk with the tool on it, after a full image of the disk. Before it, what a fresh system does by itself when it is online must not break the restore (found 2026-11-26: the automatic updates of the image, E.21). Steps in 10.4 | the host runs the restored system; what the run found is fixed or written down; 9.1 says what was done. **Status 2026-11-27:** planned; waits for M13 (user) |
| M13 | **The restored system is the old one, except one list of differences** (decided 2026-11-27, user, ADR-0042; replaces D3 for `/etc`, `var` and the accounts). One machine-readable list, in the backup, of the rules by which the restored system differs from this one, with their reasons; `send` writes it, the backup side shows it; the restore shows the whole difference as the system gives it, each line under its rule or as not explained (ADR-0057); an independent comparison checks it. M12 waits for it. Steps in 10.5 | the list is in every bundle and shown in the README, by `install` and in the plan of `restore system`; `/etc`, `var` and the accounts are restored by it; T-diff passes in the VM. **Status 2026-11-27:** planned; waits for M14 |
| M14 | **The spec for an agent** (decided 2026-11-27, user, ADR-0044): the defects of the spec fixed, two rules of editing, and the proposals whose effect is not known run as experiments against a baseline. Before M13. Steps in 10.6 | the defects fixed, the rules in `spec/README.md`, the experiments that run have their change and their baseline; the deferred ones their record. **Status 2026-11-27:** steps 1 to 4 done; the experiments run |

### 10.1 Where to start

M0 to M10 are done; how M0 and M1 were started is in `history/plan.md`. The assistant has no root on the host: code
that needs root is exercised by the user running `sudo` and pasting the output, or in the VM (CLAUDE.md).

### 10.2 M10: steps

Done 2026-11-26. Each item of its step 0 is a record of the log (ADR-0001 to ADR-0035, their texts give the item
numbers); the table of the items and the steps are in `history/plan.md`.

### 10.3 M11: what is done now

Agreed 2026-11-26 (user), with automatic commits: what does not wait for Fedora or for a decision of the user.

1. **Step 1, the warning**: done (E.5, E.11, E.21; ADR-0038, `proposed`).
2. **From step 3, the texts for the person**: done for what does not depend on step 2 (E.22: the README of the disk
   names the image of the backup); the overview of `--help` names Bazzite until step 2 names the flagships.
3. **The targeted VM run** on the Bazzite base (`test_restore`, `test_continue`): passed 2026-11-26 (E.20).
4. **Step 4**, the prefix of the disk: decided by the user, `snapshots/<subvolume>` as format 2 (ADR-0039), built with
   step 2.

What remains, and waits: **step 2**, when Fedora installs Silverblue and Kinoite from bootable container images (the
F46 plan): install Silverblue in the VM and record it beside Kinoite (E.6), the terminal of the continuation on GNOME
(E.21), the checks of 2.3 for them, their image names into `preflight.FLAGSHIPS` and the flagships into `--help`, and
the layout of ADR-0039; **step 5**, Q26 (b), only if installs from an ostree branch must still be restored then. M11 is
done when the flagships pass the VM tests on their bases (run when the user asks, E.20) and other images get the
warning.

### 10.4 M12: steps

Agreed 2026-11-26 (user): the fixes that the run needs, then the run. Steps 1 to 4 with automatic commits; 5 and 6
are the user's.

1. **Phase A next to the automatic updates** (E.21). The image of the family updates itself when online (on Bazzite
   `uupd.timer`, daily, `Persistent=true`: also soon after a boot that missed it), and rpm-ostree runs one
   transaction at a time, so A3 to A5 can fail with "Transaction in progress". Before each call of rpm-ostree that
   changes the system, phase A waits while `rpm-ostree status --json` shows a `transaction`, with a message and a
   limit, as the lock does (E.12); the target is asked, no update service is named (E.10). A6 checks what the
   booted deployment has (the arguments, the packages, after A3 the image), not that nothing is staged: an update
   staged by the system after the reboot is named in one line, not an error.
2. **A3 pins the system** (found 2026-11-26): the tag of a build (`:stable-45.20261117.1`) never moves, so after
   the rebase the automatic updates find nothing, silently. When A3 ran, the end of the restore prints the command
   that returns to the moving tag of the recorded reference (`rpm-ostree rebase …:stable`), not run: it is a
   download, the person chooses when.
3. **The spec and the code of `lib/flatpak` agree**: 7.5 says the taken directory is "followed by `flatpak
   update`", the code runs no update; the line follows the code (the restore needs no network for it; the system
   updates its Flatpaks itself).
4. **Tests.** Unit tests on the doubles (a transaction in progress, an update staged after the reboot, the hint of
   step 2); in the VM, which has no network (E.15), a concurrent transaction made locally (an `rpm-ostree kargs`
   started in the background during phase A); the VM tests of `restore system` run once.
5. **Preparation on the host, by the user:** the passphrase of the backup disk tested (`cryptsetup open
   --test-passphrase`: after the wipe it is the only key, D5); the current build installed and sent, `status`
   clean; `restore system --dry-run --device` from the disk, its output looked at; the ISO copied out of
   `~/NoBackup`, which is excluded; what the backup does not hold, by the exclusions of `config.toml` (on
   2026-11-26: `steamapps/common` 91 GB, `steamapps/downloading` 16 GB, `~/VMs` 28 GB, `~/NoBackup` 8.5 GB); a full
   image of the whole disk (Windows and the EFI partition with it) taken from a live system onto a third disk and
   read back. The installer keeps the EFI partition and Windows (dual boot, 2.2).
6. **The run, by the user:** Bazzite of the same image (`bazzite-nvidia-open`), disk encryption, the user `pedro`;
   the command of the README on the disk; the output of every phase kept. Offline works with the default answers
   (A3 no, `lib/flatpak` taken; A4 needs the network only for layered packages, which this host has none of); an
   ISO older than the backup is a downgrade of the image (7.3), so it is no older than the backup's version, or the
   system is upgraded after the restore. What it finds is fixed, then 9.1 and E.20 say what was done.

### 10.5 M13: steps

Agreed 2026-11-27 (user): model A of the restore (ADR-0042). How the list is made and checked follows the practices
found that day (ADR-0043, accepted by the user); the list labels the difference shown whole (ADR-0057). M12 starts when M13 is done. The questions marked "the user's" are decided
when the step comes.

1. **The list and its format** (a new note E.23). The list is the rules: what the program does not transfer on
   purpose, the `[[exclude]]` of the user, the noise; it does not try to name every case (ADR-0057). One JSON file of
   the bundle, `differences.json`, written by every `send` (a new file of format 1, which only adds, E.2). A row: what (`subvolume`, `etc`, `var`, `account`, `kargs`,
   `image`), the path or pattern, the attributes it concerns (content, mode, owner, xattrs), the reason, who decided
   (`user`: the `[[exclude]]` of `config.toml`; `program`), a condition (`unless`: the same machine, the same image),
   the size when known. The rows of the program are one table in the code that a test compares with the table of
   E.23, so the list is in one place of the spec.
2. **The rules of the program are found, not written from memory.** In the VM, two fresh installs of the base are
   compared with each other: what differs, minus the noise of step 5, is what makes an installation unique; that set
   bounds the rows. The two installs differ where a VM can: the disk serial, the model and MAC of the network card,
   the version of the image. A row of what a VM cannot imitate (real firmware, TPM, GPU; an image not yet released)
   has its source in its reason and says that it was not observed. Checked against the operations of `virt-sysprep`
   (`ssh-hostkeys`, `machine-id`, `dhcp-client-state`, `udev-persistent-net`, `random-seed`, …). Expected: the UUIDs
   in `fstab` and `crypttab`, the key file of the disk (D5), generated links (`resolv.conf`, `mtab`), the image's own
   bookkeeping when the image differs; and, kept on the same machine only, `machine-id`, `hostname`, the ssh host
   keys, the NVMe ids, `adjtime`. What counts as the same machine is the user's.
3. **The restore by the list.** `/etc`: every entry of the backup except the rows (replaces the groups of 7.6 and the
   default "keep the new file"). The accounts merged, not copied: users, groups, memberships, `subuid`/`subgid` of the
   backup that the fresh system lacks, by name, with the numbers of `IdMap` (7.5); whether the password hash of the
   user is taken is the user's. `var`: the whole of the backup except the rows (replaces the table of 7.5; it is what
   an update of ostree does, 3.2). The local changes of SELinux by `semanage export` at capture and `semanage import`
   at the restore, not the compiled store. Every step keeps the old state beside it (D7).
4. **Shown where the person decides.** Where only the backup exists, the rules: the README of the disk, what is not
   on this disk and why, with sizes (E.22); `install`, the same, next to the large files; a command that prints the
   list of the last capture, and `--json`. Where both sides exist, the whole difference (ADR-0057): `restore system`
   computes it between the backup and the system it is restored onto and shows it before the first question, and
   again as a report after the restore; paths and the attributes that differ for `/etc` and `var`, the accounts by
   name, the kernel arguments and the image as values; each line under the rule that explains it, a line without
   one as not explained, never dropped.
5. **The independent check, T-diff** (9.2, E.20). The comparison shares no code with the list: `rsync -n -a -HAX
   --checksum --itemize-changes` as root over `home`, `var` and `/etc` (mtree has no keyword for xattrs and would not
   see a wrong SELinux label, ADR-0043), plus the accounts, the kernel arguments and the image. The system also
   works: a set of checks named in E.20 before the test is written (proposed: `graphical.target` is reached,
   `systemctl --failed` is empty, the user logs in, the network is up). In the VM: a manifest of the source before `send`, one of the target after the
   restore; every observed difference is a row of the list or of the noise, every row of the list is observed or its
   condition did not hold. **The noise** (what a booted system changes by itself: the journal, caches, `random-seed`)
   is a separate short list, each row narrow (by attribute, not a whole directory) and with its reason, checked by a
   fresh system booted twice without a restore. Neither list is ever rewritten from an observed difference: a test
   fails on an unexplained one, and a person changes a list with a reason.
6. **For M12:** the same comparison as a recipe for the person (Q29): a manifest taken by the standard tools before the
   wipe and kept off the backup disk, compared after the restore.
7. **The VM tests**, all of them, once at the end (E.20).

### 10.6 M14: steps

Agreed 2026-11-27 (user, ADR-0044). The experiments are records of the log (type `experiment`); how each is measured
is in its record.

1. **The baseline**: `tools/nav.py report` over the transcripts of Claude Code (how the agent read the spec, what it
   changed before reading the note of a module), written into the records of the experiments. **Done 2026-11-27.**
2. **The defects** (ADR-0044): E.16 rewritten as it is now; the line of 7.5 on `flatpak update` follows the code; the
   never-transferred groups of 7.6 in one place with a test (until M13 replaces them); the note in D3 removed. **Done
   2026-11-27.**
3. **The rules** in the rules for editing of `spec/README.md`: the spec is the current state and the plan, a record is
   why; a change rewrites the text, no patches. **Done 2026-11-27.**
4. **The experiments that run**: H1 and H2 (ADR-0045, ADR-0046) together, by moving the chronicles, the closed Q and
   the done steps of M10 out of the mandatory read, and a test of its budget; H6 (ADR-0047), the test that each
   module names its note. H3 (ADR-0048) runs with M13. **Done 2026-11-27:** the mandatory read is 47.6 KB (from 79 KB), under a
   budget of 50 000 bytes; the chronicles are in `history/plan.md`; the docstrings of the modules name their notes
   (they mostly did already, ADR-0056).
5. **Revisit** each experiment when its record says; `tools/decisions.py report` lists them.

## 11. Open questions

| # | Question | Closed by |
|---|---|---|
| Q1 | **Closed 2026-11-15:** no nested subvolumes in `home` or `var` then (appendix A) | M0 |
| Q2 | **Partly answered 2026-11-15.** The installation lives inside the container, that is in `/var/lib/containers`: `/opt/AmneziaVPN`, the unit `/etc/systemd/system/AmneziaVPN.service` with its enabled symlink, `/usr/local/bin/AmneziaVPN`, `/var/log/AmneziaVPN`. None of these paths is in the host's `config-diff`, which agrees. The search used `find -xdev`, which cannot see the host `home` bind-mounted into the container, so where the profiles and keys are was open. A search of the host `home` found `~/.config/AmneziaVPN.ORG/AmneziaVPN.conf` together with the autostart entry, launchers and icon: the client profiles are in `home` and therefore in every `home` snapshot. The file's content was not opened, so it is still unknown whether the keys are in it and whether the service inside the container keeps anything of its own. For `lib/containers` this means that on this machine a working AmneziaVPN comes back only with the container (or with the recipe and the installer). Original question: Where does the AmneziaVPN service keep its settings: in `home` or inside the rootful container? Decides whether `lib/containers` is taken by default on this machine | inspection inside `vpn-root` (M0) |
| Q3 | **Closed 2026-11-15:** one passphrase line, never transferred (7.6) | M0 |
| Q4 | **Closed 2026-11-21: yes**, `mv -T --exchange` works on the mounted subvolumes (3.1, T-swap, E.20) | T-swap |
| Q5 | **Moot:** btrbk runs only with the disk present (5.3, D9) | D9 |
| Q6 | `send_compressed_data` or recompression on the target? | man page, measurement in VM |
| Q7 | **Closed 2026-11-16: yes**, `runuser` and the session bus work from a system service under SELinux (E.13) | T-notify |
| Q8 | **Closed 2026-11-21:** the installer makes the layout of the development machine; a fresh fstab has no line for the pool (E.19, Q22) | M4 |
| Q9 | Fix compression via `rootflags`? One report of a broken system after this change | try in the VM first; separate from smartsnap |
| Q10 | Which filesystem features does a fresh `mkfs.btrfs` enable, and what is the oldest kernel that can mount the backup disk? | `btrfs inspect-internal dump-super` on the enrolled disk; T-portable |
| Q12 | **Moot:** there is no budget of the rate of change (5.8, D9) | D9 |
| Q13 | **Decided 2026-11-15:** option (c), see 7.6; its assumption is Q14 | user |
| Q14 | **Closed 2026-11-21: yes**, every generated file of the recorded diff is in the fresh diff: T-etc-fresh measured on the base VM image (7.6, E.20) | T-etc-fresh |
| Q15 | Should a later version ship a catalog of known heavy locations and propose exclusions at installation? Deferred on 2026-11-15 as over-engineering for one machine whose exclusions are Steam and caches. Reasons to revisit: other people use the tool and do not know what to exclude, or the change-rate notices keep pointing at the same kinds of directories (for example build directories in projects). If revisited, add sources in order of cost: conventions (`~/.cache`, Flatpak `cache` directories), asking the programs (Steam `libraryfolders.vdf`, `podman info`, libvirt pools), `CACHEDIR.TAG` markers, hand-written entries. Knowing a program's path does not say what is disposable: on the development machine the Flatpak list accounts for under 1 GiB of 14 GiB in `home` | decide after M6 from real usage |
| Q16 | **Moot:** there is no hourly snapshot; `send` and `savepoint create` wait for the lock (E.12, D9) | D9 |
| Q17 | **Decided 2026-11-20:** a timer, `send_every` (5.5) | user |
| Q18 | **Closed by D9:** the SSD holds only what changed since the last send plus the savepoints (5.8); the guard is the free space of `check` (5.6) | D9 |
| Q11 | **Moot:** there are no old snapshots to prune besides the savepoints, which are the user's (D9) | D9 |
| Q19 | **Decided 2026-11-20:** option (a), `savepoint remove` (5.9) | user |
| Q20 | **Closed 2026-11-20:** btrbk accepts the groups of 5.3 and sends a savepoint incrementally (E.18) | host run |
| Q21 | **Two disks used in turn** (5.6 allows it). The SSD keeps one mirror snapshot, the parent of the disk sent to last, so the other disk gets a full transfer each time it comes back (no data loss, time and, briefly, twice the space on that disk). Option: a snapshot directory per disk (`_btrbk_snap/<disk>/`), one parent per disk, at the cost of one mirror snapshot per disk on the SSD | when a second disk is actually used |
| Q22 | **Decided 2026-11-21:** option (a), see 7.2 | user |
| Q23 | **Steam downloads and an excluded `common`** (found 2026-11-21 on the host: `install` listed 17 GiB under `steamapps/downloading/400750`, a game being downloaded, inside the `home` snapshot). **Partly decided 2026-11-22 (user): `downloading` (and `temp`) are excluded too (5.7)**: a download is half a game, not the person's data, and the exclusion adds no boundary, since `downloading` in `home` and an excluded `common` are already in different subvolumes. Still open: Steam assembles a download in `downloading/` and then moves it into `common/`; across a subvolume boundary `rename` fails with `EXDEV` on btrfs: does Steam fall back to a copy (slower, twice the space for a moment), or does the update fail? The answer decides whether the layout of 5.7 changes | the first game update on the host after `common` is excluded |
| Q24 | **Decided 2026-11-26:** option (c), see 7.7 C2 | user |
| Q25 | **The bootc composefs backend** (noted 2026-11-26, while weighing a release for the Fedora Atomic family). Fedora moves the Atomic Desktops to bootable containers (bootc); today every image of the family, this host too (rpm-ostree 2026.3, bootc 1.17.1, `/usr/lib/ostree/prepare-root.conf`), runs on the ostree backend, where everything below works. bootc also has a composefs backend without `/ostree`; an ostree system cannot switch to it in place, only by a new installation. What depends on ostree or rpm-ostree: the calls, built only by their owners in the table of E.10 (checked by `test_architecture`), and three paths: `/run/ostree-booted` (`preflight`), the defaults under `/usr/etc` (`restore_etc`, B6), the pool device read at `/sysroot` (`context`). On the ostree backend rpm-ostree and bootc read the same deployments: only A4 (layering, which bootc does not have) and the local kargs of A5 have no plain bootc counterpart; `config-diff` belongs to ostree, not to rpm-ostree. On the composefs backend A2 to A5 and B6 would need another source, and a restore from a backup taken on ostree onto a fresh composefs system would cross the two. The backup itself (btrfs, btrbk, LUKS, `send`, savepoints, `restore path`) does not depend on it. Nothing is prepared ahead (no interface for a backend that is not written): the owners of E.10 keep the dependence where it is, and that is where the work goes | the first image of the family that ships a composefs variant |
| Q26 | **Decided 2026-11-26:** (a) the check of 2.3; (b) only if installs from an ostree branch must still be restored (M11 step 5; what it takes is in `history/plan.md`); (c) rejected | user |
| Q27 | **Licence and publication** (noted 2026-11-26, ADR-0037: "the others can fork it if needed" assumes a public repository with a licence). Today there is neither, and the fixtures hold the real UUIDs and serials of the development machine (E.6: keep the repository private). Needs: a licence, a public history without the data of the host, and whether there are releases | the user |
| Q28 | **Removing smartsnap from a machine** (noted 2026-11-26, a question of the user: does the tool "come clean, leave clean"?). There is no `uninstall`. On the host stay what `install` and `send` wrote (4.1, E.11): `/usr/local/bin/smartsnap` and `btrbk`, `/etc/smartsnap/` with the key file of each enrolled disk (D5), the units and the udev rule (E.8), `/var/lib/smartsnap/state.json`, the bundle in `/var/home/.smartsnap/capture/`, the mirror snapshots and savepoints in `<pool>/_btrbk_snap/` and the fstab line of the pool. A restore leaves on purpose `home.before-restore.<ts>`, `var.before-restore.<ts>` and `<pool>/.smartsnap-restore/` (D7). What a removal must not do is the open part: the backups on the disk are the point and stay; a snapshot on the SSD is the parent of the next incremental `send`; what is left of the secrets is Q30. Options: (a) an `uninstall` with a plan and a confirmation (section 8), removing what `install` wrote and, asked apart, the key files and the snapshots on the SSD; (b) the list above in the user documentation, removed by hand; (c) nothing | the user |
| Q29 | **A check of a restore that does not trust smartsnap** (noted 2026-11-26, a question of the user). What can be checked against the backup: `home` as received (B1, the read-only snapshot stays in `_btrbk_snap/`, 3.4) and `home.restored` before the reboot, which differs from it only by the empty subvolumes of B4 and their `NOT-BACKED-UP.txt`. `var` is not byte-identical by design: the fresh `var` with the directories taken (7.5), owners mapped by `IdMap`, labels set by C1. `/etc`, the image and the Flatpaks are merges (7.6, phase A, C2), checked only by the tool's own verify steps (E.21). A manifest computed from the disk proves only the way disk to system; to be independent it is made by another tool from the source snapshot before `send` and kept off the disk (paths, type, mode, owner, xattrs, sha256 of content, as `bsdtar --format=mtree` gives). The VM tests already do this for T-full (E.20). Options: (a) `smartsnap verify`, which is not independent; (b) a recipe in the README of the disk (E.22) with standard tools only; (c) nothing | the user |
| Q30 | **What smartsnap protects, and from whom** (noted 2026-11-26, from the user's questions about rights, passphrases and labels; no threat model is written). Offline work is a property of the restore (2.1), not of security: the tool runs locally as root, and its risks are where the secrets lie and who can open the disk. Facts: (1) **the disk holds the secrets of the machine**: `etc.tar` of every bundle is all of `/etc` except `etc/smartsnap/keys` (E.1), so `/etc/shadow`, the NetworkManager profiles with their Wi-Fi keys and the ssh host keys, and the `home` snapshots hold the user's keys; all of it is protected only by LUKS (D5). (2) **Two key slots** (D5): the passphrase and the key file on the encrypted system disk, so root on the running machine opens the backup disk without the passphrase; `disk remove` wipes that slot (5.2). (3) **Revoking access**: `cryptsetup luksChangeKey` changes a slot and keeps the master key, so a copy of the header, which `disk enroll` (5.2 step 6) and the README (E.22) tell the person to keep, still opens the disk with the old passphrase; only `cryptsetup reencrypt` or a new disk revokes it, and smartsnap has no command for either. (4) **The label** `smartsnap-backup` of the LUKS container and of the btrfs is readable without the passphrase and says what the disk is; the tool finds the disk by UUID (D6), the label is used by the checks of `disk adopt` (5.2) and gives the path of the file manager's mount (E.22). Options, not exclusive: (a) a subsection of section 2 that names what is protected (the disk lost or stolen) and what is not (root on the running machine, a kept header with a known passphrase); (b) the README and `disk enroll` say that a header copy keeps every old passphrase valid; (c) a command that re-encrypts the disk or replaces both slots; (d) a neutral label | the user |

---

