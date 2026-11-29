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
| M12 | **A real restore of the working machine** (decided 2026-11-26, user, ADR-0041): the user wipes the partitions of this system, installs Bazzite and restores it from the backup disk with the tool on it, after a full image of the disk. Before it, what a fresh system does by itself when it is online must not break the restore (found 2026-11-26: the automatic updates of the image, E.21). Steps in 10.4 | the host runs the restored system; what the run found is fixed or written down; 9.1 says what was done. **Status 2026-11-29:** planned; waits for M13 (user) and M16 (user, ADR-0068) |
| M13 | **The restored system is the old one, except one list of differences** (decided 2026-11-27, user, ADR-0042; replaces D3 for `/etc`, `var` and the accounts). One machine-readable list, in the backup, of the rules by which the restored system differs from this one, with their reasons; `send` writes it, the backup side shows it; the restore shows the whole difference as the system gives it, each line under its rule or as not explained (ADR-0057); an independent comparison checks it. M12 waits for it. Steps in 10.5 | the list is in every bundle and shown in the README, by `install` and in the plan of `restore system`; `/etc`, `var` and the accounts are restored by it; T-diff passes in the VM. **Status 2026-11-29:** steps 1 to 4 done (E.23, E.20, 7.4–7.8) |
| M14 | **The spec for an agent** (decided 2026-11-27, user, ADR-0044): the defects of the spec fixed, two rules of editing, and the proposals whose effect is not known run as experiments against a baseline. Before M13. Steps in 10.6 | the defects fixed, the rules in `spec/README.md`, the experiments that run have their change and their baseline; the deferred ones their record. **Status 2026-11-27:** steps 1 to 4 done; the experiments run |
| M15 | **The receiving system keeps booting** (decided 2026-11-28, user, ADR-0066; after M13): the result of a restore is checked and undone when the system does not boot or work. Steps in 10.7 | an experiment in the VM decides the mechanism; the restore checks the boot and the work, rolls back by itself, and writes the result in a machine-readable report. **Status:** not started |
| M16 | **The output of the command line checked against practice** (decided 2026-11-29, user, ADR-0068; before M12, the first real use by a person): what the program shows while it works and when it ends follows prior art (ADR-0067). Steps in 10.8 | each behaviour of 10.8 has a record with its prior art and tests of it. **Status:** not started |
| M17 | **The inventory of prior art** (asked 2026-11-29, user; before the next review of the architecture, ADR-0073): every module and every machine-readable part of the spec says where it comes from, so that the few decisions of the project stand apart from what is taken or follows a model, and what is written without one is visible. Only reading and recording; what to rewrite is decided after the review. Steps in 10.9 | every module has its source and no source is empty; each machine-readable part of the spec has its writer, its reader, its prior art and the chosen form. **Status 2026-11-29:** steps 0 to 3 done (ADR-0075 to ADR-0079; E.10); ADR-0077 and Q31 wait for the user |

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

M13 is kept as one folder of a change (ADR-0048, ADR-0058): `spec/changes/m13-list-of-differences/`, with its why
(`proposal.md`), its steps and their state (`tasks.md`), and the new text of the sections it rewrites, until
their code is written (`delta/`). While it runs, the bundle may differ from format 1 and no build of M13 is installed
on the host (ADR-0059).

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

### 10.7 M15: steps

1. **The experiment** in the VM: whether greenboot on Bazzite checks a boot and rolls the deployment back, and with
   which checks; whether `/etc` written into a new deployment leaves the fresh one bootable from GRUB.
2. **The mechanism**, one record per decision the experiment supports: where B6 writes `/etc`, the checks of the boot
   and of the work, how the exchange of `var` is undone, the machine-readable report.
3. **Whether M12 waits for M15** is the user's, decided before M12 starts.

### 10.8 M16: steps

The behaviours of the output found without a model on 2026-11-29 (ADR-0068) and not taken up by step 4 of M13, which
takes the format of sizes, the layout of plans and `--json`. Each is checked against its prior art and written with a
record (ADR-0067):

1. **The progress of long operations**: `btrfs send` and `receive` of tens of GB in `send` and `restore system`,
   which show nothing while they run (to be checked against what they print now).
2. **`--quiet` and `--verbose`**: there are none.
3. **The text of the notifications** (`notify`, E.13).

### 10.9 M17: steps

M17 is kept as one folder of a change (ADR-0048, ADR-0058): `spec/changes/m17-inventory-of-prior-art/`, with its why
(`proposal.md`) and its steps and their state (`tasks.md`).

## 11. Open questions

The full text of a long question is in `spec/data/questions.json` (ADR-0080).

| # | Question | Closed by |
|---|---|---|
| Q1 | **Closed 2026-11-15:** no nested subvolumes in `home` or `var` then (appendix A) | M0 |
| Q2 | **Where the AmneziaVPN service keeps its settings.** Partly answered 2026-11-15 | inspection inside `vpn-root` (M0) |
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
| Q15 | **A catalog of known heavy locations, proposed at installation?** Deferred 2026-11-15 | decide after M6 from real usage |
| Q16 | **Moot:** there is no hourly snapshot; `send` and `savepoint create` wait for the lock (E.12, D9) | D9 |
| Q17 | **Decided 2026-11-20:** a timer, `send_every` (5.5) | user |
| Q18 | **Closed by D9:** the SSD holds only what changed since the last send plus the savepoints (5.8); the guard is the free space of `check` (5.6) | D9 |
| Q11 | **Moot:** there are no old snapshots to prune besides the savepoints, which are the user's (D9) | D9 |
| Q19 | **Decided 2026-11-20:** option (a), `savepoint remove` (5.9) | user |
| Q20 | **Closed 2026-11-20:** btrbk accepts the groups of 5.3 and sends a savepoint incrementally (E.18) | host run |
| Q21 | **Two disks used in turn** | when a second disk is actually used |
| Q22 | **Decided 2026-11-21:** option (a), see 7.2 | user |
| Q23 | **Steam downloads and an excluded `common`.** Partly decided 2026-11-22 | the first game update on the host after `common` is excluded |
| Q24 | **Decided 2026-11-26:** option (c), see 7.7 C2 | user |
| Q25 | **The bootc composefs backend** | the first image of the family that ships a composefs variant |
| Q26 | **Decided 2026-11-26:** (a) the check of 2.3; (b) only if installs from an ostree branch must still be restored (M11 step 5; what it takes is in `history/plan.md`); (c) rejected | user |
| Q27 | **Licence and publication** | the user |
| Q28 | **Removing smartsnap from a machine** | the user |
| Q29 | **A check of a restore that does not trust smartsnap** | the user |
| Q30 | **What smartsnap protects, and from whom** | the user |
| Q31 | **`config.toml` an inner format?** Changed only by commands, it would follow ADR-0079 and `config_edit` would go | the user |

---

