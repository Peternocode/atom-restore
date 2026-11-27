## 10. Milestones

| # | Content | Done when |
|---|---|---|
| M0 | Host fixes by the user: pool UUID in fstab; list nested subvolumes; read `/etc/crypttab`; locate AmneziaVPN settings | open questions Q1–Q3 answered |
| M1 | Skeleton, command runner, preflight, `capture`, unit tests | bundle produced on the host; level-1 tests pass. **Status 2026-11-15: done.** 98 unit tests pass; a real `sudo smartsnap capture` produced a bundle of 15 files with no warnings; all non-synthetic fixtures are recordings. New open question from the recorded diff: Q13 (needed before M5) |
| M2 | `install`, `disk enroll`, generated btrbk configs, units, `send`, `check`, notifications, `exclude` | T-plug, T-foreign, T-notify pass on the host with a real disk. **Status 2026-11-16:** every command is implemented (steps 1 to 7: generated files, `exclude`, `install`, `snapshot`, `notify` and `check`, `disk enroll` and `disk list`, `send`); `disk adopt` is a stub that belongs to M5 (C4). Level-1 tests pass. On the host: `tools/loop-test.sh` passes (2026-11-16); the first real `send` worked (E.16), led to `target_preserve_min latest`, and that fix is confirmed on the host; T-foreign and T-plug (leftovers of a pulled disk, started by udev) passed on the host; the notification from the udev-started service was seen; not seen: an interruption in the middle of a long transfer (E.16). **Status: M2 is done** |
| M3 | `status`, `list`, `restore path` | T-portable passes; a file and a `var` directory restored on the host. **Status 2026-11-16:** `list`, `restore path` and `status` are implemented (E.17), level-1 tests pass; T-portable and the restores of a file and of a `var` directory passed on the host, **M3 is done**; `space` and the budget of `status` (5.8) are not part of it, both were dropped with D9 |
| M3.5 | The mirror (D9): one btrbk config with the `mirror` and `savepoint` groups (5.3), snapshot inside `send`, `send --if-connected` and its daily timer, `savepoint create` and `savepoint list` (5.9), `list` marks savepoints; `snapshot`, `space`, the hourly timer and `[retention]`/`[budget]` removed; `install` replaces the old units and configs on a machine that has them. Notes E.8, E.12, E.16 and E.17 rewritten, E.18 for savepoints. On the host the first mirror `send` lets btrbk remove the old hourly snapshots on the SSD and thin the disk to `target_keep`: that is the intended purge, shown to the user with `btrbk … run -n` before it happens | T-mirror, T-savepoint, T-timer pass on the host; level-1 tests pass. **Status 2026-11-20:** implemented (E.18, and the notes it names); level-1 tests pass, lint passes. On the host: the first mirror sends, Q20, `savepoint create` and `remove` on this machine, T-timer without a disk (E.18); T-mirror and T-savepoint passed. **2026-11-21:** T-timer passed with the disk left plugged in and spun down (E.18). M3.5 done |
| M4 | VM harness | base image built; a no-op test runs unattended. **Status 2026-11-21:** `tools/vm.py` and its QEMU image (E.19); `~/VMs` excluded with no-CoW; the base image installed with the real installer (driven over QMP, E.19), sealed; `vm.py noop` passed unattended in 42 s (LUKS unlocked by credential, ssh as root, journal over vsock, power-off, overlay removed). Q8 answered. **M4 is done** |
| M5 | `restore system` | T-swap, T-chain, T-etc, T-var, T-ids, T-resume, T-full, T-other-machine pass. **Status 2026-11-21:** plan of the VM tests and data set (E.20), Q22 decided (7.2); harness additions done (shared backup disk, SMBIOS, copying the build, reboot); T-swap passed (Q4) and T-etc-fresh measured (Q14), both in `vmtests/`. `restore system`: the steps, the pool, phase A and phase B for `home` written (E.21) and passed end to end in the VM (`vmtests/test_restore.py`, E.20). B6 (`/etc`, 7.6) written (E.21) and passed in the VM with T-etc (E.20); phase A moved to `restore_os`. The template of choices decided (section 8, 2026-11-22), written in `ui`, B6 moved onto it; B7 (`var`, 7.5, module `restore_var`) written (E.21) and passed in the VM with T-var and T-ids (E.20). T-hands-off passed in the VM (9.2): the units moved to `/usr/local/lib/systemd/system` (E.8, E.11), `send` refuses a disk opened by hand (E.16). `disk remove` added (5.2, E.14; for moving a backup disk to a larger partition). B9 and phase C (C1, C2, C5; module `restore_after`) written (E.21) and passed in the VM (E.20). C3 deferred; C4 printed by phase C, `disk adopt` written (5.2, E.14); both and T-chain passed in the VM (E.20). T-resume, T-full and T-other-machine passed in the VM (E.20); the cache of the prepared source is done (E.20). **2026-11-22: M5 is done**: every test of its row passes in the VM. Later, a task of its own: the questions of `install` (5.2 steps 5 and 6) and the list of C2 (7.7) onto the template of section 8. **Done 2026-11-23** (section 8, E.11, E.21): `install` asks its two choices with the template before writing anything (`--keep-btrbk-timer` added), C2 with `--flatpak-skip APP`. |
| M6 | README on disk, a restore that continues by itself, one supervised drill of level 3. **Scope decided 2026-11-23 (user):** the user documentation is deferred until the architecture settles (it would go stale first and costs upkeep now); the README on the disk stays, because it is read when the machine and its repository are lost. **The restore continues by itself** (7.1, 7.2, E.21): `--device` opens the disk, the tool asks to reboot and reboots, an autostart entry opens the same command after the next login. Order: the continuation and `--device` (code, unit and VM tests), then the README on the disk, rewritten for D9, savepoints and this procedure and refreshed by every `send`, then the drill. **Status 2026-11-23:** every VM test passed on the commit that closed M5; `--device`, the reboot question with `--reboot` and the continuation are written and passed in the VM (E.21, E.20); the README on the disk is written (E.22) and checked in the same VM test. Next: the drill (level 3, on the host, by the user), which also checks the two things the VM cannot: the graphical login that opens the terminal, and the file manager's mount. Pre-check on the host 2026-11-23: a test entry in `/etc/xdg/autostart` (`konsole -e sh -c "echo autostart works; read x"`) opened Konsole after the graphical login, so the system-wide entry and Konsole work on the host. **Drill, first pass 2026-11-23:** the send started by plugging the disk in wrote the README and the copy of the tool; Dolphin mounted the disk at `/run/media/pedro/smartsnap-backup`; `restore system --device` with that mount used it without a passphrase, `--backup-root` at it found the same backup, and with the disk closed `--device` asked for the passphrase, opened it read-only and closed it again (also after a wrong passphrase); `list` and `restore path` from the disk, and the README's `cp -a`, gave back the same file; no autostart entry, no `.smartsnap-restore` and no failed unit afterwards. Found and fixed: the dry run stopped after an empty phase A (E.21), and the README's `home.<time>` was read as a pattern to fill in (E.22). Also seen: Dolphin's "Unmount" of the USB disk powered it off (it had to be plugged in again; nothing of smartsnap). **Second pass, the same day, with the fixed build installed:** the dry run with `--device` (disk closed) says that phase A has nothing to do and plans phase B on the host's own backup of 19:30: B1, B2, B4 with the three excluded subvolumes (`steamapps/downloading`, `NoBackup`, `VMs` no-CoW), B5; B6 takes nothing, keeps the two CUPS files changed since the backup, 32 equal, 85 never transferred; B7 takes `lib/flatpak`, `lib/containers`, `lib/bluetooth`, `lib/fprint` and `usrlocal`, 15.3 GiB to copy with 19.3 GiB free on the pool; and ends with the line about phase C. **M6 is done** (2026-11-23): the real `restore system` is never run on the working machine (9.1), its steps passed in the VM (E.20), and the drill covered what only the host has. The code for machines installed before D9 (E.11) stays: this host is one of them, so the condition for removing it has not come | drill completed and written up |
| M7 | Quality of the tests (decided 2026-11-24, user, after a review of how the project checks itself): measure what the tests catch, not only what they reach; a hook runs them before every commit; a rule for recording the fixtures again. `tools/measure.py` (branch coverage, mutation testing of the modules of data safety), `tools/hooks/pre-commit`, E.6 and E.15 | the first measurements and the classes of survivors recorded in E.15; the survivors in the checks of the steps, in the command lines of the owners of E.10 and in what the person is told to type have tests; the hook is set up. **Status 2026-11-24:** done (E.15). Changed from "every survivor has a test or a reason": of 669, most fall into a few classes that are not bugs, and one reason per class is worth more than 669 notes. **Then (same day):** fuzzing of the readers of outside data (E.15), which found five readers that crashed on broken input; fixed |
| M8 | No network in a run (decided 2026-11-25, user: no needless writes to the SSD and no time spent on downloads; the minimal version). E.15, E.19, E.20 | the hook runs the unit tests and the lint without the network; the VMs have none (`restrict=on`); busybox from `vm.py fetch`, the Flatpak of the data set built in the VM. **Status 2026-11-25:** done on the host: the unit tests and the lint pass without the network, the local Flatpak installs without the network (on the host, into a scratch installation), the fetched busybox loads and gives the name the data script uses. Not run in the VM: by decision of the user the next VM run waits for the tests on other distributions, and checks M8 there (E.20). **2026-11-26:** checked in the VM run of M9 step 3 (E.20): every VM test passed without the network; M8 is done |
| M9 | Checks on the Fedora Atomic family (decided 2026-11-26, user; Bazzite stays the only supported system, 2.3 unchanged). 1. Install a fresh Kinoite in the VM; record its `ostree admin config-diff`, `rpm-ostree status --json` and the layout of its subvolumes as a second fixture beside those of the fresh Bazzite (E.6), and run the unit tests of B6 and of the preflight on them, to find the rules fitted to Bazzite. 2. Check that the installer of Kinoite makes a `var` subvolume (the assumption of 2.3). 3. The first VM run after M8, which is also the check of M8 (E.20). 4. What steps 1 to 3 find is fixed by the rule of E.10 (ask the target, list only meaning). Not part of it: support of other images in 2.3, a neutral prefix on the backup disk, user documentation and a release; each is decided apart, on signals of use | the records of Kinoite in the fixtures and the tests on them pass, or their differences are written down; the VM run without the network passed. **Status 2026-11-26: done.** Step 3: every VM test passed without the network (E.20), M8 closed. Steps 1 and 2: Kinoite 44.1.7 installed in the VM (E.19) and recorded (`tests/fixtures/kinoite-*`); its installer makes the same top-level `root`, `home` and `var` and mounts them by name, so the layout checks of 2.3 pass (`test_preflight`); its kernel arguments differ from Bazzite's only in what an installation binds, plus Bazzite's own `bluetooth.disable_ertm=1` (`test_restore_os`); B6, which takes its reference from the fresh system, takes nothing the system wrote itself on a fresh-to-fresh restore of Kinoite (`test_restore_etc`); the 22 entries only Bazzite's fresh `/etc` has (`bazzite/*`, `cardwire`, `.linuxbrew`, …) and the 13 only Kinoite's (`plasma-setup-done`, the `system.control` drop-ins of its setup user) are handled by that reference or by the never groups. Kinoite has `konsole` and no `xdg-terminal-exec` or `ujust`, which the fallbacks of E.10 cover. Found: a Kinoite from Fedora's ISO boots an ostree branch, not a container image, and `capture` refuses it: Q26, decided apart; the reader now names the branch |
| M10 | Discipline by zones and a decision log (decided 2026-11-26, user, after a review of the project's discipline against best practices: the delivered program, development, and the formats on the backup disk follow different rules; a rule of the program had leaked into development, and choices of the assistant stood in the spec as decisions). Steps in 10.2 | the decision log and its guard test exist and every decision of this milestone is a record in it; the zones are written in section 4; each layer of checking has a test of what it covers (fuzzer, lint, mutation modules); golden files of the disk formats are read and written by the tests; the items of 10.2 are done or recorded as rejected or deferred; one VM run on the Bazzite base passed; the architecture review run again, numbers before and after. **Status 2026-11-26: done.** Steps 1 to 6 and items 26 to 28 (added during it) are done; 36 records in the log (`spec/DECISIONS.md`), 4 of them `proposed`. Found on the way and fixed: `read_tar` on a damaged archive and phase A trusting the shape of `rpm-ostree status` (the fuzzer, E.15), `check` and `status` trusting the shape of `state.json` (the property tests), no unit test reaching the apply of C1 (mutation testing, E.15), a race in T-resume (E.20). The VM run passed (E.20: 37.6 GB instead of 57.5 GB); fuzzing and mutation of the changed functions in E.15. The architecture again, before (`fc1ddb4`) and after: 38 modules both, 185 and 186 internal edges (`render` and `snapshots` take the prefix from `parsers`), no cycles; `selinuxenabled` asked in one module instead of two; `test_architecture` passes. Open, for the user: item 17 (the digest of a staged deployment, when the host stages an update), the golden files of format 1 to look at once (ADR-0034), and the `proposed` records (`tools/decisions.py report`) |
| M11 | **The flagships** (decided 2026-11-26, user, ADR-0037): Bazzite, Silverblue and Kinoite are supported; every other image that passes the checks of 2.3 is used with a warning that it is untested, not refused. Silverblue and Kinoite come when Fedora installs them from bootable container images (the F46 plan), the same mechanism as Bazzite. Steps, none started: 1. the warning for an image that is not a flagship (`install`, `restore system`), the flagship names as a table of meaning (E.10); 2. when Fedora's images exist: install Silverblue in the VM and record it beside Kinoite (E.6), the terminal of the continuation on GNOME (E.21), the checks of 2.3 for them; 3. the texts for the person (`--help`, the README of the disk, E.22); 4. the prefix `bazzite_` on the disk (E.2): decided, `snapshots/<subvolume>` as format 2, built with step 2 (ADR-0039); 5. Q26 (b) only if installs from an ostree branch must still be restored then | flagships pass the VM tests on their bases (run when the user asks, E.20); other images get the warning. **Status 2026-11-26:** planned; waits for Fedora's move to bootable containers |
| M12 | **A real restore of the working machine** (decided 2026-11-26, user, ADR-0041): the user wipes the partitions of this system, installs Bazzite and restores it from the backup disk with the tool on it, after a full image of the disk. Before it, what a fresh system does by itself when it is online must not break the restore (found 2026-11-26: the automatic updates of the image, E.21). Steps in 10.4 | the host runs the restored system; what the run found is fixed or written down; 9.1 says what was done. **Status 2026-11-27:** planned; waits for M13 (user) |
| M13 | **The restored system is the old one, except one list of differences** (decided 2026-11-27, user, ADR-0042; replaces D3 for `/etc`, `var` and the accounts). One machine-readable list, in the backup, says how the restored system will differ from this one and why; `send` writes it, the backup side and the restore show it; an independent comparison checks it. M12 waits for it. Steps in 10.5 | the list is in every bundle and shown in the README, by `install` and in the plan of `restore system`; `/etc`, `var` and the accounts are restored by it; T-diff passes in the VM. **Status 2026-11-27:** planned; waits for M14 |
| M14 | **The spec for an agent** (decided 2026-11-27, user, ADR-0044): the defects of the spec fixed, two rules of editing, and the proposals whose effect is not known run as experiments against a baseline. Before M13. Steps in 10.6 | the defects fixed, the rules in `spec/README.md`, the experiments that run have their change and their baseline; the deferred ones their record. **Status 2026-11-27:** step 1 done |

### 10.1 Where to start

M0 and M1 are independent and start in parallel; nothing in M1 needs the answers from M0.

M0, run by the user (results go into Appendix A):

```
sudo btrfs subvolume list /var/mnt/btr_pool
sudo cat /etc/crypttab
sudo sed -i 's/^UUID=b9b80d18-072c-45b0-b7c7-df942d5f3c1b \/var\/mnt\/btr_pool/UUID=fb6940c7-716a-4e33-8975-a1384c9c7ae1 \/var\/mnt\/btr_pool/' /etc/fstab
distrobox enter --root vpn-root -- sh -c 'find / -xdev -iname "*amnezia*" 2>/dev/null'
```

M1, first working session:

1. `git init` in the project directory; ignore `*.iso` and VM images.
2. Repository layout:

   ```
   smartsnap            development launcher: runs src/ in place (`sudo ./smartsnap capture`)
   src/smartsnap/       the package; unit and README templates are embedded as strings (E.10)
   tools/build.py       builds build/smartsnap, the single-file zipapp that is installed and put on the disk
   tests/               unittest modules (the unit tests are standard library only, 4.3)
   tests/fixtures/      captured outputs of rpm-ostree, ostree, lsblk, btrfs, findmnt
   spec/                the specification (spec/README.md is its index)
   ```

3. Order of implementation inside M1: command runner with dry-run and logging → argument parser with all commands of section 8 as stubs returning exit code 3 → preflight (2.3) → `capture` (5.4) → tests for the parsers.
4. Fixtures are recorded from this machine once; commands that need root are run by the user and their output saved to `tests/fixtures/`.

Development workflow: the assistant has no root on the host. Code that needs root is exercised either by the user running `sudo ./smartsnap <command>` and pasting the output, or in the VM from M4 on. For that reason M4 may be pulled forward to directly after M1 if the back-and-forth becomes slow.

Details intentionally left to implementation, to be written into this document when they are fixed: full text of the unit files and the udev rule, JSON schemas of `manifest.json`, `machine.json`, `subvolumes.json` and `state.json`, wording of notifications.


### 10.2 M10: steps

Agreed 2026-11-26 (user) with the defaults below; in step 1 each item became a record of the decision log (index
`spec/DECISIONS.md`), `accepted` when it is the user's, so the reasons live there and this list stays a list. One VM run, at the end.

**Step 0, the items** (numbers used in the records; *deferred* and *not taken* are recorded too, with the reason):

| # | Item | Default | Record |
|---|---|---|---|
| A | Form of the decision log: one file per decision as in record 0009 of the `claude-skills` repository (MADR, status, decision-makers, supersession, a `Decision:` trailer, a guard test), plus three things the ADR tools compared on 2026-11-26 have and it lacks: a **Confirmation** (MADR 4.0: how the decision is checked; here it names the tests that hold it, and the guard test checks that they exist, so a decision held by no check shows); a **revisit-when** condition for `proposed` and deferred records; a **warning when a commit changes a decision of the spec without a `Decision:` trailer** (AdrPlus checks before a commit whether a change needs a record, by an agent; here by the guard). The guard also checks the chains of supersession both ways and reports the `proposed` records and how long since each was touched (as `report-open-questions.ts` of foxhole). Not taken: `consulted`/`informed` (one person decides), a static site, a CLI of its own | taken | ADR-0001, ADR-0002 |
| 1 | The disk prefix `bazzite_` defined once, in `parsers`, as `SAVEPOINT_SUFFIX` is; a test | taken | ADR-0003 |
| 2 | The Fedora Atomic Desktops as a secondary goal in 2.1, as an intention; 2.3 unchanged | taken | ADR-0004 |
| 3 | `PhaseB` and `check_fstab` out of `restore_system` into a `restore_home` | deferred: it moves B1–B5, the exchange of the live `home`, for tidiness only | ADR-0005 |
| 4 | One function in `context` that says whether SELinux is enabled, for the four places that decide about labels | taken | ADR-0006 |
| 5 | A test that `bazzite` appears only in the tables of meaning, the prefix and listed texts for the person | taken | ADR-0007 |
| 6 | `restorecon`, `chcon`, `selinuxenabled` in the table of owners of E.10 | taken | ADR-0008 |
| 7 | shellcheck over `vmtests/*.sh` | taken | ADR-0009 |
| 8 | Only `test_restore` copies `lib/flatpak` for real; `test_continue` and `test_other_machine` keep it with `--var-keep`; `test_resume` interrupts a copy of a directory of its own (about 0.5 GB, `--var-take`); about 20 GB less per run. Replaces the reason in E.20 ("the fresh system with them is the realistic case") for these three | taken | ADR-0010 |
| 9 | A test that every reader of outside data is a row of the fuzzer or an exemption with its reason: found by name (`parse_*`, `read_*`) and by what it parses (`json.loads`, `tarfile`, `tomllib`, `configparser`); the naming rule in E.10 | taken | ADR-0011 |
| 10 | The readers of the backup disk in the fuzzer: `restore_etc.read_tar`, `bundle.open_bundle`, `parsers.parse_snapshot_name`, `snapshots.read_labels` | taken | ADR-0012 |
| 11 | The rule of development in E.15: the best tool for the task, in the virtual environment; not taking one needs a reason other than "it is a dependency"; the mention of `mypy`, which neither the environment nor `lint.sh` has, removed | taken | ADR-0013 |
| 12 | Hypothesis in the virtual environment, tests in `tests/prop/` that the hook skips without it: a stateful test that interrupts `restore system` on the doubles after any step and checks that a rerun reaches the same state and removes nothing; round trips (marker, snapshot names, edits of `config.toml`); structured inputs for the JSON and tar readers | taken | ADR-0014 |
| 13 | Dependencies of the program (2.1): allowed when pure Python, packed into the file, supporting Python 3.9, and the gain named | taken | ADR-0015 |
| 14 | The three zones in section 4: the delivered program, development, the formats on the backup disk; aim, constraints and checks of each, by reference | taken | ADR-0016 |
| 15 | Before a milestone is closed: `tools/measure.py mutants` over the functions it changed, and `tools/measure.py fuzz` with a new seed | taken | ADR-0017 |
| 16 | `/var/tmp/smartsnap-dist` in one place of the harness instead of three | taken | ADR-0018 |
| 17 | The user checks on the host, when an update is staged, that `rpm-ostree status --json` shows the digest of the staged deployment (the assumption of A3, E.21) | taken | ADR-0019 |
| 18 | Inputs on which the fuzzer found a crash kept as regression cases next to the golden files | taken | ADR-0020 |
| 19 | A test that every `*.sh` and `*.py` of the project is under its linter | taken | ADR-0021 |
| 20 | A test that the modules of `[tool.mutmut]` are the modules of data safety that E.15 names | taken | ADR-0022 |
| 21 | A map of the layers in E.15: layer, the class of defects it catches, its known holes | taken | ADR-0023 |
| 22 | The virtual environment declared in `pyproject.toml` as `[dependency-groups]` instead of comments in the scripts | taken | ADR-0024 |
| 23 | Recorded as rejected, with the reason: overlays in RAM (14 GB of RAM, a run needs about 19 GB), compressed base images (the guest disks are LUKS: 9667 MB became 9641 MB), a narrower key of the cache of the source (a stale source would hide a fault of `send`) | taken | ADR-0025, ADR-0026, ADR-0027 |
| 24 | Atheris (coverage-guided fuzzing): `proposed`, to be taken when a wheel exists for the Python of the development machine (none for 3.15 on 2026-11-26) | deferred | ADR-0028 |
| 25 | Not taken, recorded: a field "oldest version that wrote this disk" (one format and one writer so far); OpenSSF Scorecard (made for a public repository with CI) | not taken | ADR-0029, ADR-0030 |
| 26 | The test files by zone (4.3): the zone from a rule, E.15 lists only what the rule cannot place, a test that fails on a file in no zone, and the counts per zone in the hook and in the reports instead of one number (user, 2026-11-26, after the step 5 report) | taken | ADR-0032, ADR-0033 |
| 27 | The lists of exceptions in the tests stay next to their rule; the spec names them | taken | ADR-0033 |
| 28 | The golden files frozen: a test fails on a change of `disk-format-<n>/` after it was added; the user sees format 1 once | taken | ADR-0034 |
| 29 | A report of the sections of the spec that no test reads | not taken | ADR-0035 |

**Step 1, the decision log** (the base: every later item is a record). The first record is the practice itself (item
A), adapted: the spec stays the one source of what is true now and refers to records by number; a record says why,
who decided, what was rejected and what it replaces. Files `spec/adr/NNNN-slug.md` and the index `spec/DECISIONS.md`;
`tests/test_decisions.py` after the guard of `claude-skills` (numbering, front matter, index, every `ADR-NNNN`
reference, every `Decision:` trailer); `test_spec` and the index of this spec take the new files. A choice of the
assistant that the user has not answered is written `proposed`; `accepted` with `decision-makers: [user]` only on the
user's word (a rule in CLAUDE.md). Minimum first: Appendix B stays as the history before the log, with a pointer to
it; D1–D9 and the decided Q stay where they are. A review of provenance lists the decisions of the spec without the
mark of the user, for the user to confirm or reject. Records of the items of step 0, and of item 23.

**Step 2, the zones** (items 14, 21, 11, 13): the subsection of section 4, the map of the layers in E.15, the two rules
of dependencies.

**Step 3, the formats on the disk** (items 10, 9, 18): golden files in `tests/fixtures/disk-format-1/` (the bundle,
the marker, `savepoints.json`, `state.json`) as the current version writes them; a test that the reader reads them and
the writer writes the same; the rule in E.2 that a change of what is written only adds fields or takes a new format
number; the readers of the disk in the fuzzer, seeded from the golden files; the test of completeness of the fuzzer;
every crash found fixed with its case kept.

**Step 4, the program** (items 1, 5, 4, 6, 2).

**Step 5, development** (items 7, 19, 16, 22, 12, 15, 20, 8).

**Step 6, closing:** items 26, 27 and 28 after the VM run; one full VM run on the Bazzite base (steps 4 and 5 change code that every scenario runs, and item
8 changes the scenarios); the architecture review again, with the numbers before and after; the mutation and fuzzing
runs of item 15; item 17 when the host stages an update.

---

### 10.3 M11: what is done now

Agreed 2026-11-26 (user), with automatic commits: only what does not wait for Fedora or for a decision of the user.

1. **Step 1, the warning.** `install` and `restore system` print a warning when the booted image is not a flagship;
   `send`, from its timer, does not. The flagships are a table of meaning (E.10) of image names
   (`parsers.image_name`), and today it holds only Bazzite (`ghcr.io/ublue-os/bazzite` and its variants): the names
   of Fedora's future images of Silverblue and Kinoite are not known yet, and they join it in step 2. The rpm-ostree
   call belongs to `preflight` (owners, E.10); the table is one more allowed place of the word Bazzite
   (`test_architecture.BAZZITE_ALLOWED`). Unit tests: a Bazzite image has no warning, another image (Aurora,
   synthetic from the recorded status) has one, a system from an ostree branch keeps the refusal of 2.3. The
   choices that are the assistant's (where to warn, the wording, the table holding Bazzite alone) are a `proposed`
   record.
   **Done 2026-11-26** (E.5, E.11, E.21; record ADR-0038, `proposed`): `preflight.untested_image_warning` and
   `preflight.FLAGSHIPS`; the warning is the first line of the plan of `install` and follows the preflight of
   `restore system`.
2. **From step 3:** the texts for the person (`--help`, the README of the disk, E.22) get the wording that does not
   depend on step 2; what names the supported systems waits for it.
   **Done 2026-11-26** (E.22): the README of the disk names the image of the backup, from the capture of the same
   `send`, instead of "Bazzite", so it holds for every image (A2 refuses another one, 7.3); the overview of
   `--help` says what smartsnap does (ADR-0036) and still names Bazzite, which step 2 changes into the flagships.
3. **One targeted VM run** on the Bazzite base, about 20 GB: the tests that go through `install` and
   `restore system` (`test_restore`, `test_continue`), not the full run. A base of Aurora or Bluefin, to see the
   warning on a real system, only if the user asks (about 15 GB and a download).
   **Done 2026-11-26** on the build of steps 1 and 2: `test_restore` (989 s) and `test_continue` (251 s) passed;
   23.8 GB written (the source prepared again, since the build changed the key of its cache, 7.2 GB). `test_continue`
   now also checks that the README names the image of the VM and that a flagship gets no warning. The other VM tests
   did not run (E.20 would run them all for a change of `send`, `target` and `install`; this step is the run agreed
   instead).
4. **Stop** on anything at the level of the vision (what smartsnap promises, the format of the disk, the systems it
   supports): the prefix `bazzite_` (step 4) is the user's, not part of this.
   **Step 4 decided 2026-11-26 (user, ADR-0039):** `snapshots/home` and `snapshots/var` instead of `bazzite_home`
   and `bazzite_var`, as format 2 of the disk; `send` moves an old disk by renaming, the readers read both. Carried
   out with step 2, not now.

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
found that day (ADR-0043, `proposed`). M12 starts when M13 is done. The questions marked "the user's" are decided
when the step comes.

1. **The list and its format** (a new note E.23). One JSON file of the bundle, `differences.json`, written by every
   `send` (a new file of format 1, which only adds, E.2). A row: what (`subvolume`, `etc`, `var`, `account`, `kargs`,
   `image`), the path or pattern, the attributes it concerns (content, mode, owner, xattrs), the reason, who decided
   (`user`: the `[[exclude]]` of `config.toml`; `program`), a condition (`unless`: the same machine, the same image),
   the size when known. The rows of the program are one table in the code that a test compares with the table of
   E.23, so the list is in one place of the spec.
2. **The rows of the program are found, not written from memory.** In the VM, two fresh installs of the base are
   compared with each other: what differs, minus the noise of step 5, is what makes an installation unique; that set
   bounds the rows (a row outside it needs its own reason). Checked against the operations of `virt-sysprep`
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
4. **Shown where the person decides.** The README of the disk: what is not on this disk and why, with sizes (E.22).
   `install`: the same, next to the large files. A command that prints the list of the last capture, and `--json`.
   `restore system`: the list of the backup, plus what is learnt only on the fresh system (another machine, another
   image), before the first question.
5. **The independent check, T-diff** (9.2, E.20). The comparison shares no code with the list: `rsync -n -a -HAX
   --checksum --itemize-changes` or `bsdtar --format=mtree` over `home`, `var` and `/etc`, plus the accounts, the
   kernel arguments and the image. In the VM: a manifest of the source before `send`, one of the target after the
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
   never-transferred groups of 7.6 in one place with a test (until M13 replaces them); the note in D3 removed.
3. **The rules** in the rules for editing of `spec/README.md`: the spec is the current state and the plan, a record is
   why; a change rewrites the text, no patches.
4. **The reads visible**: CLAUDE.md asks the agent to read the spec with the Read tool.
5. **The experiments that run**: H1 and H2 (ADR-0045, ADR-0046) together, by moving the chronicles, the closed Q and
   the done steps of M10 out of the mandatory read, and a test of its budget; H6 (ADR-0047), the test that each
   module names its note. H3 (ADR-0048) runs with M13.
6. **Revisit** each experiment when its record says; `tools/decisions.py report` lists them.

## 11. Open questions

| # | Question | Closed by |
|---|---|---|
| Q1 | Which nested subvolumes exist now? **Answered 2026-11-15: none** inside `home` or `var`; top level holds `root`, `home`, `var` and three `home` snapshots in `_btrbk_snap` (`1557`, `1600` from 14 Nov and `20261115T0002` from the old daily timer) | `sudo btrfs subvolume list /var/mnt/btr_pool` (M0) |
| Q2 | **Partly answered 2026-11-15.** The installation lives inside the container, that is in `/var/lib/containers`: `/opt/AmneziaVPN`, the unit `/etc/systemd/system/AmneziaVPN.service` with its enabled symlink, `/usr/local/bin/AmneziaVPN`, `/var/log/AmneziaVPN`. None of these paths is in the host's `config-diff`, which agrees. The search used `find -xdev`, which cannot see the host `home` bind-mounted into the container, so where the profiles and keys are was open. A search of the host `home` found `~/.config/AmneziaVPN.ORG/AmneziaVPN.conf` together with the autostart entry, launchers and icon: the client profiles are in `home` and therefore in every `home` snapshot. The file's content was not opened, so it is still unknown whether the keys are in it and whether the service inside the container keeps anything of its own. For `lib/containers` this means that on this machine a working AmneziaVPN comes back only with the container (or with the recipe and the installer). Original question: Where does the AmneziaVPN service keep its settings: in `home` or inside the rootful container? Decides whether `lib/containers` is taken by default on this machine | inspection inside `vpn-root` (M0) |
| Q3 | **Answered 2026-11-15:** one line, `luks-b9b80d18-… UUID=b9b80d18-… none discard,x-initrd.attach` (passphrase at boot, no key file). It is never transferred (7.6) and needs no special handling. Original question: What does the current `/etc/crypttab` contain? | `sudo cat /etc/crypttab` (M0) |
| Q4 | **Answered 2026-11-21: yes.** T-swap in the VM exchanged the mounted `home` and `var` with `mv -T --exchange`; the running system kept its subvolumes, the next boot mounted the new ones, no new failed units (E.20). The fallback of 7.4 (two renames) is not needed on this kernel. Original question: does `mv -T --exchange` work on mounted subvolumes on this kernel? | T-swap |
| Q5 | **Moot since D9 (2026-11-20):** btrbk runs only with the disk present, so the case of an absent target with one config does not arise. Original question: does btrbk treat an absent target path exactly as read from the source (cleanup skipped)? | D9 |
| Q6 | `send_compressed_data` or recompression on the target? | man page, measurement in VM |
| Q7 | **Answered 2026-11-16 on the host: yes.** The notification of `smartsnap-send.service`, a system service started by udev, reached the desktop session through `runuser` and the session bus (`notify_user`, E.13), with SELinux enforcing (M2, T-notify). Original question: does `runuser` + session bus work under SELinux from a system service? | T-notify |
| Q8 | **Answered 2026-11-21 (base VM image, E.19):** the same as the development machine: EFI 600 MiB, `/boot` ext4 2 GiB, the rest LUKS2 with btrfs subvolumes `root`, `home`, `var` at the top level, mounted by `subvol=`. The fresh fstab has no line for the pool top level. Original question: which partition layout does the current live-ISO installer produce by default? | building the base VM image (M4) |
| Q9 | Fix compression via `rootflags`? One report of a broken system after this change | try in the VM first; separate from smartsnap |
| Q10 | Which filesystem features does a fresh `mkfs.btrfs` enable, and what is the oldest kernel that can mount the backup disk? | `btrfs inspect-internal dump-super` on the enrolled disk; T-portable |
| Q12 | **Dropped with D9 (2026-11-20):** there is no change-rate budget to measure (5.8). The question was whether `btrfs subvolume find-new` is accurate and cheap enough as the hourly measure of written data | D9 |
| Q13 | **Decided 2026-11-15: option (c), with the default taken from a comparison with the fresh system's own diff (7.6).** The question was: how should 7.6 choose files from `config-diff`? The recorded diff (E.7) shows that a never-list of 12 files leaves 79 mostly generated files. Options: (a) extend the never-list by pattern for the groups of E.7; (b) invert to an allowlist of path prefixes; (c) hybrid: never-list for the groups that are always wrong (accounts, install-specific, image bookkeeping, policy store, runtime state), and the rest shown grouped in the plan for confirmation. Recommendation: (c), default action "take" for unlisted files, because an allowlist would silently drop user changes in places nobody thought of (`sudoers.d`, `ssh`, `udev/rules.d`, `sysctl.d`) | closed by decision; the assumption behind it is Q14 |
| Q14 | **Answered 2026-11-21: yes, all of them** (T-etc-fresh on the base VM image, 7.6, E.20): every generated file of the recorded diff is in the fresh diff; only the user's decisions are absent. No pattern moves into the never-transferred groups. Original question: does a fresh installation's `config-diff` contain most of the 79 generated files of the recorded diff (E.7)? | T-etc-fresh on the base VM image (M4/M5) |
| Q15 | Should a later version ship a catalog of known heavy locations and propose exclusions at installation? Deferred on 2026-11-15 as over-engineering for one machine whose exclusions are Steam and caches. Reasons to revisit: other people use the tool and do not know what to exclude, or the change-rate notices keep pointing at the same kinds of directories (for example build directories in projects). If revisited, add sources in order of cost: conventions (`~/.cache`, Flatpak `cache` directories), asking the programs (Steam `libraryfolders.vdf`, `podman info`, libvirt pools), `CACHEDIR.TAG` markers, hand-written entries. Knowing a program's path does not say what is disposable: on the development machine the Flatpak list accounts for under 1 GiB of 14 GiB in `home` | decide after M6 from real usage |
| Q16 | **Moot since D9 (2026-11-20):** there is no hourly snapshot to wait for the lock of a long `send`. The savepoint command waits for the lock like `send` does (E.12) and says so | D9 |
| Q17 | **Reopened and decided 2026-11-20: a timer.** The first answer (2026-11-19, no timer) missed the case behind the user's complaint: a disk that stays plugged in and has spun down never produces a plug-in event, so its backup grew stale. `smartsnap-send.timer` (`send_every`, default daily) runs `send --if-connected` (5.5) | decided by the user |
| Q18 | **Closed by D9 (2026-11-20).** The history must never be able to take the space the live data needs (user, 2026-11-19). Under D9 the SSD holds only what changed since the last send plus the savepoints (5.8), so the only guard left is the free-space threshold of `check` (5.6). Measured before D9 on 2026-11-19: live data 68.4 GiB, used on the pool 75 GiB, about 7 GiB of history | D9 |
| Q11 | **Moot since D9 (2026-11-20):** there are no old snapshots to prune besides the savepoints, which are the user's. Original question: should a later version prune old snapshots automatically when free space runs out? | D9 |
| Q19 | **Decided 2026-11-20 (user): option (a).** `savepoint remove <name>` is the one command that deletes a subvolume: confirmation with the label, the date and the space it frees; the SSD copies go at once, the disk copies at once if the disk is connected, otherwise at its next `send` (5.9). Option (b), no command and `btrfs subvolume delete` by hand, was rejected: a savepoint that is hard to remove is a tail the user cannot get rid of | decided by the user |
| Q20 | **Answered 2026-11-20 on the host:** btrbk 0.32.7 accepts the two sections per subvolume, `btrbk run mirror` leaves the savepoints alone on the SSD and the disk, and `btrbk resume savepoint` sends a savepoint incrementally against the mirror snapshots (`>>>`); `btrbk snapshot` needs `--preserve` when the disk is not mounted (E.18). Original question: do the group layout of 5.3 and the savepoint transfer work as read in the source? | host run (E.18) |
| Q21 | **Two disks used in turn** (5.6 allows it). The SSD keeps one mirror snapshot, the parent of the disk sent to last, so the other disk gets a full transfer each time it comes back (no data loss, time and, briefly, twice the space on that disk). Option: a snapshot directory per disk (`_btrbk_snap/<disk>/`), one parent per disk, at the cost of one mirror snapshot per disk on the SSD | when a second disk is actually used |
| Q22 | **Decided 2026-11-21 (user): option (a), see 7.2.** `restore system` mounts the pool top level itself and adds its fstab line, shown in the plan. Found in M4: a fresh fstab has no line for it (E.19), which would also block C4, because the checks of 2.3 require the pool mounted and `install` only warns about a missing line (E.11). Rejected: (b) stop and print the commands, because the line follows from the layout already decided and is not the person's choice | decided by the user |
| Q23 | **Steam downloads and an excluded `common`** (found 2026-11-21 on the host: `install` listed 17 GiB under `steamapps/downloading/400750`, a game being downloaded, inside the `home` snapshot). **Partly decided 2026-11-22 (user): `downloading` (and `temp`) are excluded too (5.7)**: a download is half a game, not the person's data, and the exclusion adds no boundary, since `downloading` in `home` and an excluded `common` are already in different subvolumes. Still open: Steam assembles a download in `downloading/` and then moves it into `common/`; across a subvolume boundary `rename` fails with `EXDEV` on btrfs: does Steam fall back to a copy (slower, twice the space for a moment), or does the update fail? The answer decides whether the layout of 5.7 changes | the first game update on the host after `common` is excluded |
| Q24 | **Decided 2026-11-26 (user): option (c), see 7.7 C2.** **System Flatpak overrides when `lib/flatpak` is not taken** (found 2026-11-25, while choosing the Flatpak of the VM data set). The table of section 2 (00-core) puts the Flatpak overrides in `home`; that holds for the user's (`~/.local/share/flatpak/overrides`), but `flatpak override --system` writes `/var/lib/flatpak/overrides`, which is inside `lib/flatpak`. When B7 keeps the fresh `lib/flatpak` (7.5) and C2 installs the applications again (7.7), those overrides are lost, and nothing says so. Options: (a) C2 also brings back `overrides/` of the backup, as an item of its template; (b) the plan of B7 names the overrides that would be lost when `lib/flatpak` is kept; (c) accepted and written down as not covered, since the person's own overrides are mostly per user. **On the host, 2026-11-25:** `/var/lib/flatpak/overrides` has 8 files (`global`, Firefox, LibreOffice, protontricks, the Bluetooth bus for three browsers, `dri` for xivlauncher), all written in the same minute (2026-11-21 09:28) by the image's `bazzite-flatpak-manager` (`flatpak override`, run by its unit when its version changes, the version kept in `/etc/bazzite/flatpak_manager_version`); none looks made by hand. A fresh system gets them from the same unit, so for the image's own overrides the loss does not happen; it concerns only overrides the person adds with `--system` (Flatseal writes the user's) | the user: whether system overrides of their own are used, and which option |
| Q25 | **The bootc composefs backend** (noted 2026-11-26, while weighing a release for the Fedora Atomic family). Fedora moves the Atomic Desktops to bootable containers (bootc); today every image of the family, this host too (rpm-ostree 2026.3, bootc 1.17.1, `/usr/lib/ostree/prepare-root.conf`), runs on the ostree backend, where everything below works. bootc also has a composefs backend without `/ostree`; an ostree system cannot switch to it in place, only by a new installation. What depends on ostree or rpm-ostree: the calls, built only by their owners in the table of E.10 (checked by `test_architecture`), and three paths: `/run/ostree-booted` (`preflight`), the defaults under `/usr/etc` (`restore_etc`, B6), the pool device read at `/sysroot` (`context`). On the ostree backend rpm-ostree and bootc read the same deployments: only A4 (layering, which bootc does not have) and the local kargs of A5 have no plain bootc counterpart; `config-diff` belongs to ostree, not to rpm-ostree. On the composefs backend A2 to A5 and B6 would need another source, and a restore from a backup taken on ostree onto a fresh composefs system would cross the two. The backup itself (btrfs, btrbk, LUKS, `send`, savepoints, `restore path`) does not depend on it. Nothing is prepared ahead (no interface for a backend that is not written): the owners of E.10 keep the dependence where it is, and that is where the work goes | the first image of the family that ships a composefs variant |
| Q26 | **Decided 2026-11-26 (user): (a) now, (b) if the Fedora Atomic Desktops are ever supported; (c) rejected**, because smartsnap does not tell the person how to set up their system. (a) is in place: the check "booted from a container image" of 2.3, so `install` (and every other command with the checks) refuses a branch at once and names it; the reader of `capture` keeps its own refusal. What (b) takes is weighed in the session of 2026-11-26: a field "image or branch" in `image.json`, A2 by the branch without its release, A3 by `rpm-ostree deploy <checksum>` and verify by the booted checksum, a recorded commit that Fedora's server no longer has said in the plan, and a second base in the VM runs (E.20). **A system booted from an ostree branch** (found 2026-11-26, M9). Fedora's own ISOs deploy a branch, not a container image: the fresh Kinoite 44 boots `fedora:fedora/44/x86_64/kinoite` (stateroot `fedora`), and its `rpm-ostree status --json` has an `origin` and no `container-image-reference`. `capture` therefore refuses there (the reader names the branch), so every `send` would fail, while the preflight of 2.3 passes (`/run/ostree-booted` exists). Bazzite and the other Universal Blue images always boot an image, so this host is not affected. Options: (a) keep the refusal and move it into the preflight as a check of 2.3, "booted from a container image", so that `install` refuses at once instead of each `send`; (b) support branches: A2 compares the branch without its release (`fedora/*/x86_64/kinoite`), A3 deploys a version with `rpm-ostree deploy`; (c) tell the person to rebase to Fedora's image of the same desktop first (`quay.io/fedora-ostree-desktops/kinoite:44`) Open with (b) (architecture review, 2026-11-26): `image.json` is read in three places, `restore_os` (A2, A3), `restore_system` (the description of the backup) and `snapshots` (the version that `list` shows); whether the new field "image or branch" matters to the last two | the user, when an image other than Bazzite is to be supported (M9 does not) |
| Q27 | **Licence and publication** (noted 2026-11-26, ADR-0037: "the others can fork it if needed" assumes a public repository with a licence). Today there is neither, and the fixtures hold the real UUIDs and serials of the development machine (E.6: keep the repository private). Needs: a licence, a public history without the data of the host, and whether there are releases | the user |
| Q28 | **Removing smartsnap from a machine** (noted 2026-11-26, a question of the user: does the tool "come clean, leave clean"?). There is no `uninstall`. On the host stay what `install` and `send` wrote (4.1, E.11): `/usr/local/bin/smartsnap` and `btrbk`, `/etc/smartsnap/` with the key file of each enrolled disk (D5), the units and the udev rule (E.8), `/var/lib/smartsnap/state.json`, the bundle in `/var/home/.smartsnap/capture/`, the mirror snapshots and savepoints in `<pool>/_btrbk_snap/` and the fstab line of the pool. A restore leaves on purpose `home.before-restore.<ts>`, `var.before-restore.<ts>` and `<pool>/.smartsnap-restore/` (D7). What a removal must not do is the open part: the backups on the disk are the point and stay; a snapshot on the SSD is the parent of the next incremental `send`; what is left of the secrets is Q30. Options: (a) an `uninstall` with a plan and a confirmation (section 8), removing what `install` wrote and, asked apart, the key files and the snapshots on the SSD; (b) the list above in the user documentation, removed by hand; (c) nothing | the user |
| Q29 | **A check of a restore that does not trust smartsnap** (noted 2026-11-26, a question of the user). What can be checked against the backup: `home` as received (B1, the read-only snapshot stays in `_btrbk_snap/`, 3.4) and `home.restored` before the reboot, which differs from it only by the empty subvolumes of B4 and their `NOT-BACKED-UP.txt`. `var` is not byte-identical by design: the fresh `var` with the directories taken (7.5), owners mapped by `IdMap`, labels set by C1. `/etc`, the image and the Flatpaks are merges (7.6, phase A, C2), checked only by the tool's own verify steps (E.21). A manifest computed from the disk proves only the way disk to system; to be independent it is made by another tool from the source snapshot before `send` and kept off the disk (paths, type, mode, owner, xattrs, sha256 of content, as `bsdtar --format=mtree` gives). The VM tests already do this for T-full (E.20). Options: (a) `smartsnap verify`, which is not independent; (b) a recipe in the README of the disk (E.22) with standard tools only; (c) nothing | the user |
| Q30 | **What smartsnap protects, and from whom** (noted 2026-11-26, from the user's questions about rights, passphrases and labels; no threat model is written). Offline work is a property of the restore (2.1), not of security: the tool runs locally as root, and its risks are where the secrets lie and who can open the disk. Facts: (1) **the disk holds the secrets of the machine**: `etc.tar` of every bundle is all of `/etc` except `etc/smartsnap/keys` (E.1), so `/etc/shadow`, the NetworkManager profiles with their Wi-Fi keys and the ssh host keys, and the `home` snapshots hold the user's keys; all of it is protected only by LUKS (D5). (2) **Two key slots** (D5): the passphrase and the key file on the encrypted system disk, so root on the running machine opens the backup disk without the passphrase; `disk remove` wipes that slot (5.2). (3) **Revoking access**: `cryptsetup luksChangeKey` changes a slot and keeps the master key, so a copy of the header, which `disk enroll` (5.2 step 6) and the README (E.22) tell the person to keep, still opens the disk with the old passphrase; only `cryptsetup reencrypt` or a new disk revokes it, and smartsnap has no command for either. (4) **The label** `smartsnap-backup` of the LUKS container and of the btrfs is readable without the passphrase and says what the disk is; the tool finds the disk by UUID (D6), the label is used by the checks of `disk adopt` (5.2) and gives the path of the file manager's mount (E.22). Options, not exclusive: (a) a subsection of section 2 that names what is protected (the disk lost or stolen) and what is not (root on the running machine, a kept header with a known passphrase); (b) the README and `disk enroll` say that a header copy keeps every old passphrase valid; (c) a command that re-encrypts the disk or replaces both slots; (d) a neutral label | the user |

---

