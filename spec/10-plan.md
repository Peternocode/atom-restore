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
| M12 | **A real restore of the working machine** (decided 2026-11-26, user, ADR-0041): the user wipes the partitions of this system, installs Bazzite and restores it from the backup disk with the tool on it, after a full image of the disk. Before it, what a fresh system does by itself when it is online must not break the restore (found 2026-11-26: the automatic updates of the image, E.21). Steps in 10.4 | the host runs the restored system; what the run found is fixed or written down; 9.1 says what was done. **Status 2026-12-01:** planned |
| M13 | **The restored system is the old one, except one list of differences** (decided 2026-11-27, user, ADR-0042; replaces D3 for `/etc`, `var` and the accounts). One machine-readable list, in the backup, of the rules by which the restored system differs from this one, with their reasons; `send` writes it, the backup side shows it; the restore shows the whole difference as the system gives it, each line under its rule or as not explained (ADR-0057); an independent comparison checks it. M12 waits for it. Steps in 10.5 | the list is in every bundle and shown in the README, by `install` and in the plan of `restore system`; `/etc`, `var` and the accounts are restored by it; T-diff passes in the VM. **Done 2026-11-30** (ADR-0042, ADR-0057 to ADR-0065, ADR-0087 to ADR-0090; 7.4–7.8, E.20, E.23): the list in the bundle and shown where the person decides, `/etc`, `var` and the accounts restored by it, T-diff and every VM test passed; the bundle is in format 2; the folder is `history/changes/m13-list-of-differences/` |
| M14 | **The spec for an agent** (decided 2026-11-27, user, ADR-0044): the defects of the spec fixed, two rules of editing, and the proposals whose effect is not known run as experiments against a baseline. Steps in 10.6 | the defects fixed, the rules in `spec/README.md`, the experiments that run have their change and their baseline; the deferred ones their record. **Status 2026-11-27:** steps 1 to 4 done; the experiments run |
| M15 | **The receiving system keeps booting** (decided 2026-11-28, user, ADR-0066): the result of a restore is checked and undone when the system does not boot or work. Steps in 10.7 | an experiment in the VM decides the mechanism; the restore checks the boot and the work, keeps the way back (ADR-0106: nothing rests on the automatic rollback), and writes the result in a machine-readable report. **Done 2026-12-05** (ADR-0105, ADR-0106, ADR-0108; 7.2, E.20): the copy (A0), the checks and `outcome.json` (C6); the way back followed in the VM, the copy taken in the boot menu with the keyboard |
| M16 | **The output of the command line checked against practice** (decided 2026-11-29, user, ADR-0068; before M12, the first real use by a person): what the program shows while it works and when it ends follows prior art (ADR-0067). Steps in 10.8 | each behaviour of 10.8 has a record with its prior art and tests of it. **Done 2026-12-01** (ADR-0093, ADR-0094, ADR-0095, proposed; E.13, E.16, E.21): the progress of `btrfs receive` read beside the stream in `send` and `restore system`, the notifications named in words with the program's own lines, every warning on stderr, no `--quiet` yet; every VM test passed |
| M17 | **The inventory of prior art** (asked 2026-11-29, user; before the next review of the architecture, ADR-0073): every module and every machine-readable part of the spec says where it comes from, so that the few decisions of the project stand apart from what is taken or follows a model, and what is written without one is visible. Only reading and recording; what to rewrite is decided after the review. Steps in 10.9 | every module has its source and no source is empty; each machine-readable part of the spec has its writer, its reader, its prior art and the chosen form. **Done 2026-11-29** (ADR-0073 to ADR-0079, ADR-0083 to ADR-0085; E.10): every module and every D of section 1 has its source (`spec/data/sources.json`); the review is in `history/changes/m17-inventory-of-prior-art/review.md`; its rewrites are placed in M13 (step 6a), M15 and M18 |
| M18 | **The owners of the policies** (decided 2026-11-29, user, ADR-0084; from the review of M17): each decision that holds for the whole program and is not a module has one owner, written as data and checked by one test. Steps in 10.10 | the file of the owners in `spec/data/` and its one test replace the three tests of today; the deletes of the standard library are rows of it (F1); the mutated modules follow from it (F2); `commit-msg` reads `spec/data/`. **Done 2026-12-05** (ADR-0084; ADR-0101, proposed; E.10, E.15) |
| M19 | **The languages the program runs on** (decided 2026-12-01, user, ADR-0092; before M16): every file the program puts on a system says what runs it, every language of the program has its row, and every recorded system has the interpreters, their versions and the modules the code uses, or a reason. Steps in 10.11 | a file the program carries, a language, a module or a version that a recorded system lacks without a written reason fails a test; the portable part is checked against Python 3.9 with what it calls; a deprecation fails a unit test. **Done 2026-12-01** (ADR-0092, E.5, E.15): the carried files, their kinds, a row per language (python3, perl, sh), the modules and the versions recorded for Bazzite 44 and 45 and Kinoite 44; vermin derives 3.8 against the stated 3.9 |
| M20 | **The name of the program in one place** (decided 2026-12-01, user, ADR-0096; before M12, whose real backup disk would carry the old name): the name is one constant from which every name shown to a person or written on a system or a disk is built; the internal names are neutral; a test finds the name written anywhere else. Steps in 10.12 | a literal of the name outside the constant fails a test; every value is unchanged (the unit tests untouched, every VM test passes); the spec says how the rename is done. **Done 2026-12-01** (ADR-0096; E.10, E.20): the name is `NAME`, a test finds it written anywhere else, and every VM test passed |

<!-- closed ["M0", "M1", "M2", "M3", "M3.5", "M4", "M5", "M6", "M7", "M8", "M9", "M10", "M13", "M15", "M16", "M17", "M18", "M19", "M20"] -->
<!-- work {"id": "M6.docs", "waits": ["the architecture settles"]} -->
<!-- work {"id": "M10.user", "waits": ["user: ADR-0019 and the `proposed` records"]} -->

### 10.1 Where to start

What is next is derived, not written (ADR-0099, an experiment): `tools/plan.py report`. Each open item has one
comment `work` with `after` (labels; empty: none), `waits` (what is outside the plan) or `limited-by` (`on`, `may`,
`may-not`, `lifted-when`); a milestone that is done moves to the comment `closed`. A change of the order is a change
of these comments. How M0 and M1 were started is in `history/plan.md`. The assistant has no root on the host: code
that needs root is exercised by the user running `sudo` and pasting the output, or in the VM (CLAUDE.md).

### 10.2 M10: steps

Done 2026-11-26. Each item of its step 0 is a record of the log (ADR-0001 to ADR-0035, their texts give the item
numbers); the table of the items and the steps are in `history/plan.md`.

### 10.3 M11: what is done now

<!-- work {"id": "M11", "limited-by": {"on": "Fedora's bootable container images", "may": "what does not wait for Fedora or for a decision of the user", "may-not": "step 2, the layout of ADR-0039 built with it, step 5", "lifted-when": "Fedora installs Silverblue and Kinoite from bootable container images"}} -->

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
the layout of ADR-0039, and btrbk without the Perl that these images lack (Q33); **step 5**, Q26 (b), only if installs from an ostree branch must still be restored then. M11 is
done when the flagships pass the VM tests on their bases (run when the user asks, E.20) and other images get the
warning.

### 10.4 M12: steps

<!-- work {"id": "M12", "after": ["M13", "M15", "M16", "M20"]} -->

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
   --test-passphrase`: after the wipe it is the only key, D5); the old `smartsnap` put aside first (looked at on the
   host 2026-12-06: its timers are enabled, its units are in `/usr/local/lib/systemd/system`, its udev rule is
   `90-smartsnap.rules`, its program `/usr/local/bin/smartsnap`; the new build uses other names and other places, so
   both would send to the one disk): `sudo systemctl disable smartsnap-send.timer smartsnap-check.timer`, `sudo rm
   /etc/udev/rules.d/90-smartsnap.rules`, `sudo udevadm control --reload`; the old units and program stay, nothing
   starts them; **`/etc/smartsnap` stays** until the new copy is taken and the passphrase tested (its `keys` hold the
   key this machine opens the disk with); the current build installed and sent, `status`
   clean (the disk carries the old label and marker, which the new build does not read (ADR-0096, a clean break):
   `disk adopt` refuses it, so it is formatted again by `disk enroll`, its old backups go and the first `send` is a
   full one; the passphrase tested is the one set there; the exclusions by `exclude add`, as `install` says); `restore system --dry-run --device` from the disk, its output looked at; the ISO copied out of
   `~/NoBackup`, which is excluded; what the backup does not hold, by `atom-restore differences` (on
   2026-11-26: `steamapps/common` 91 GB, `steamapps/downloading` 16 GB, `~/VMs` 28 GB, `~/NoBackup` 8.5 GB); a full
   image of the whole disk (Windows and the EFI partition with it) taken from a live system onto a third disk and
   read back. The installer keeps the EFI partition and Windows (dual boot, 2.2).
6. **The run, by the user:** Bazzite of the same image (`bazzite-nvidia-open`), disk encryption, the user `pedro`;
   the command of the README on the disk; the output of every phase kept. Offline works with the default answers
   (A3 no, `lib/flatpak` taken; A4 needs the network only for layered packages, which this host has none of); an
   ISO older than the backup is a downgrade of the image (7.3), so it is no older than the backup's version, or the
   system is upgraded after the restore. What it finds is fixed, then 9.1 and E.20 say what was done.

Looked at 2026-12-05, before the run (not yet decided what changes):

- Steps 1 and 2 are done (the wait; the command back to the moving tag printed at the end); step 4: the unit tests and `T-busy` (09-testing) are done, the run of the VM tests of `restore system` is not.
- Step 1 waits on the lock of the tools and the status of rpm-ostree (ADR-0112); that `bootc`, which pulls the image
  of Bazzite, holds the same lock is not checked: a pull needs the network, and the VM has none.
- The working machine runs Bazzite 45; `test_restore` passed on `base3` (45), the other VM tests ran on 44 only.
- The working machine still has the build of the old name, its units and configuration; step 5 says nothing of
  removing them, and the rename is a clean break (ADR-0096).
- The boot menu was tried in the VM only: not on this hardware, nor beside Windows.
- Fixed 2026-12-05: the timers did not start after a reboot (units below `/var`; ADR-0110, E.8). The working
  machine has the fault until it gets a build with the fix.

Looked at 2026-12-09, after the run (offline: stopped at a boot, Q41; again with the network: through). A and B are
in `state.json`, the data works (the user), the copy of A0 booted; no C5, C6 or `outcome.json` (Q43). Questions: Q41 to Q48.
Steps with no open decision (8 says how), not done:

7. **The plan of A0 shows the size of the difference** that `difference-before` measures.
8. **A refusal ends with words, not a closed terminal:** what stopped, that the same command continues, Enter to close.

### 10.5 M13: steps

Done 2026-11-30. Its folder, with its why and its steps, is `history/changes/m13-list-of-differences/` (ADR-0058);
the new format of the bundle is recorded (ADR-0087), so a build of M13 may be installed on the host (ADR-0059).

### 10.6 M14: steps

<!-- work {"id": "M14", "waits": ["the revisit of each experiment, as its record says"]} -->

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

1. **The experiment** in the VM (done 2026-12-05, ADR-0102: greenboot is there; its rollback needs `/sysroot/ostree/bootc`): whether greenboot on Bazzite checks a boot and rolls the deployment back, and with
   which checks; whether `/etc` written into a new deployment leaves the fresh one bootable from GRUB.
2. **The mechanism**, by the four rules of ADR-0106 and ADR-0105, one record per decision the experiment supports: where B6 writes `/etc`, the checks of the boot
   and of the work, how the exchange of `var` is undone, the machine-readable report.
3. **M12 waits for M15** (decided 2026-12-05, user, ADR-0100).

Before step 2 (done 2026-12-05, E.10 `text`): the time in names (F6 of the review of M17, ADR-0085): one rule and one owner of the
formats of a time; a name put aside carries the local time with its offset (ADR-0086).

### 10.8 M16: steps

The behaviours of the output found without a model on 2026-11-29 (ADR-0068) and not taken up by step 4 of M13, which
Done 2026-12-01. takes the format of sizes, the layout of plans and `--json`. Each is checked against its prior art and written with a
record (ADR-0067):

1. **The progress of long operations**: `btrfs send` and `receive` of tens of GB in `send` and `restore system`,
   which show nothing while they run (to be checked against what they print now).
2. **`--quiet` and `--verbose`**: `-v/--verbose` exists (every external command); `--quiet` does not.
3. **The text of the notifications** (`notify`, E.13).

### 10.9 M17: steps

Done 2026-11-29. Its folder, with its why, its steps, the inventory, the owners of the policies and the review, is
`history/changes/m17-inventory-of-prior-art/` (ADR-0058).

### 10.10 M18: steps

Done 2026-12-05. From the review of M17 (`history/changes/m17-inventory-of-prior-art/review.md`, F1 and F2;
ADR-0084). The owners of the policies: E.10; the mutated modules: E.15; the hook `commit-msg` warns also on a change
of the rules kept in `spec/data/` (`tools/decisions.py`, `RULE_DATA`).

### 10.11 M19: steps

Done 2026-12-01 (user, ADR-0092), with automatic commits; each step extends the check of ADR-0091 (E.5, where it is described as it is now):

1. **The carried files derived**: every write of an executable file in the code names the file it carries; a write
   the reading cannot place fails the test, so a new carried file is seen.
2. **The kind of each carried file and the table of the languages** (`spec/data/languages.json`): a `#!` script
   names its interpreter, an ELF file its architecture, its loader and the newest glibc it calls; a file of another
   kind, or a language without a row, fails the test.
3. **The modules as needs**: what the code imports of Python and btrbk `use`s of Perl, asked of each system.
4. **The versions in the records**: each language's version on each recorded system, against the stated minimum;
   the bases recorded again; a record from the image run as a container, for a system with no VM base.
5. **The minimum from the code and the deprecations**: vermin on the portable part (Python 3.9, D8) and on the whole
   program; a deprecation warning of the code fails a unit test.
6. **The spec**: E.5 and E.15 say it as it is.

### 10.12 M20: steps

Done 2026-12-01.

The name stays `smartsnap` in this milestone; the new one is the user's, chosen later, and the rename is a clean
break (ADR-0096). Each step keeps every value as it is.

1. **The record and the rule**: ADR-0096; E.10 says where the name lives and what may hold it.
2. **The constant**: `NAME` in `src/smartsnap/__init__.py`; the paths, units, labels, mappings, the help
   (`%(prog)s`, `prog` from the constant) and the messages built from it; `notify` and `tools/build.py` too.
3. **The internal names neutral**: the class of the program's errors, the variables of the tools (such as
   `SMARTSNAP_VM_BASE`), the data of the VM tests (the Flatpak `org.smartsnap.Hello`, the remote, user and group
   `smartsnap-*`), the docstrings and comments ("the program").
4. **The test**: the name in a string, docstring or comment of the code outside the constant fails it, and a planted
   one is found.
5. **The way to rename** in the spec: change the constant, replace the name in the tests and the spec but not in the
   history, record again the disk formats and the systems, run every VM test.
6. **Every VM test** (E.20).

## 11. Open questions

The questions, open and closed, are in `spec/data/questions.json` (ADR-0081): for each its status, title,
what closes it and, for a long one, its full text. The full text of a closed one is in `history/plan.md`.

---

