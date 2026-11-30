# M13: tasks

Moved from 10.5, where only a pointer is left; the numbers of the steps are those that ADR-0042, ADR-0043 and
ADR-0057 cite. A step is marked **Done** with its date when its code and its delta are committed.

Agreed 2026-11-27 (user): model A of the restore (ADR-0042). How the list is made and checked follows the practices
found that day (ADR-0043); the list labels the difference shown whole (ADR-0057). The questions marked "the user's"
are decided when the step comes.

1. **The list and its format** (a new note E.23). The list is the rules: what the program does not transfer on
   purpose, the `[[exclude]]` of the user, the noise; it does not try to name every case (ADR-0057). One JSON file of
   the bundle, `differences.json`, written by every `send` (a new file of format 1, which only adds, E.2). A row: what (`subvolume`, `etc`, `var`, `account`, `kargs`,
   `image`), the path or pattern, the attributes it concerns (content, mode, owner, xattrs), the reason, who decided
   (`user`: the `[[exclude]]` of `config.toml`; `program`), a condition (`unless`: the same machine, the same image),
   the size when known. The rows of the program are one table in the code that a test compares with the table of
   E.23, so the list is in one place of the spec.
   **Done 2026-11-28** (E.23, module `differences`): the rules of the program are the groups that 7.6 and 7.5 held
   (their one place is now E.23 and `differences.PROGRAM_RULES`), plus a row per nested subvolume, `user` or `system`.
   Not yet in the list: the rows of `account`, `kargs` and `image`, and the directories of `var` taken only on the
   same machine (`lib/bluetooth`, `lib/fprint`, `lib/boltd`, with `unless`); they come with steps 2 and 3, where the
   restore starts to use the list. `size` is `null` until step 4 shows sizes.
2. **The rules of the program are found, not written from memory.** In the VM, two fresh installs of the base are
   compared with each other: what differs, minus the noise of step 5, is what makes an installation unique; that set
   bounds the rows. The two installs differ where a VM can: the disk serial, the model and MAC of the network card,
   the version of the image. A row of what a VM cannot imitate (real firmware, TPM, GPU; an image not yet released)
   has its source in its reason and says that it was not observed. Checked against the operations of `virt-sysprep`
   (`ssh-hostkeys`, `machine-id`, `dhcp-client-state`, `udev-persistent-net`, `random-seed`, …). Expected: the UUIDs
   in `fstab` and `crypttab`, the key file of the disk (D5), generated links (`resolv.conf`, `mtab`), the image's own
   bookkeeping when the image differs; and, kept on the same machine only, `machine-id`, `hostname`, the ssh host
   keys, the NVMe ids, `adjtime`. The same machine is `restore_var.same_machine` (E.21), one definition for every
   rule with `unless: same machine` (ADR-0061).
   **Done 2026-11-28** (E.20, "The observation of installations"; ADR-0062, `proposed`): three installations, noise
   50 lines, unique 57, image 552 971. Six rules added to E.23 from it (three with `unless: same machine`); what is
   left unexplained is listed there with what explains it.
3. **The restore by the list.** `/etc`: every entry that the `config-diff` of the backup marks `A` or `M`, except the
   rows (among them, since ADR-0065, `written by both systems`); the other entries are the defaults of the old image, which the new image brings in its own version (the
   observation of step 2: 256 such files differ between two images; ADR-0062). This replaces the groups of 7.6 and the
   default "keep the new file". The accounts merged, not copied: users, groups, memberships, `subuid`/`subgid` of the
   backup that the fresh system lacks, by name, with the numbers of `IdMap` (7.5); whether the password hash of the
   user is taken is the user's. `var`: the whole of the backup except the rows (replaces the table of 7.5; it is what
   an update of ostree does, 3.2). The local changes of SELinux by `semanage export` at capture and `semanage import`
   at the restore, not the compiled store. The identity of the computer (`machine-id`, `hostname`, the ssh host keys)
   is one item of the template, not a line per file (ADR-0061). Every step keeps the old state beside it (D7).
   The parts, each committed when done: (a) `/etc` by `config-diff` and the identity of the computer **done
   2026-11-28** (ADR-0064, `proposed`); (b) the accounts merged **done 2026-11-28**; (c) `var` received, the rows from the fresh `var`
   (ADR-0063) **done 2026-11-28**; (d) SELinux by `semanage` **done 2026-11-28**; (e) the rest of the inventory, the hashes of `/usr/etc`, the test of the
   architecture **done 2026-11-28**.
   **The inventory** (2026-11-28, user): every table of the code that acts as a rule or a mark outside E.23, and where
   it goes. The step is not done while one is left; a test of the architecture then checks that the rules live in
   `differences` only (`test_the_rules_of_the_list_live_in_differences_only`, done).
   - [x] `restore_os.INSTALL_BOUND_KARGS`: the rows `kargs` of E.23.
   - [x] `restore_var.OFFERED`, the directories of the same machine (`lib/bluetooth`, `lib/fprint`, `lib/boltd`): rows
         with `unless: same machine`.
   - [x] `restore_var.OFFERED`, the directories offered always (`lib/flatpak`, `lib/containers`, `usrlocal`) and
         `NOTES`: no choice once `var` is taken whole; what follows from them (C2 installs nothing, the old
         `/usr/local/bin/smartsnap`) is shown in step 4.
   - [x] The system overrides of Flatpak not brought back (Q24): they come with `var` taken whole; Q24 (c) holds
         only for `--var-keep lib/flatpak`.
   - [x] `capture.ETC_TAR_EXCLUDES`: taken from the rule of E.23 that already names `smartsnap/keys`, not a second list.
   - [x] `restore_var.IdMap`, the owners lost or renumbered: the accounts merged first (`B6.accounts`); an id of
         an account this system lacks keeps its number and the plan of B7 names it. The rows `account` of
         `differences.json`: with step 4.
   - [x] `restore_etc.decide`, "changed on both; the fresh one is kept": a rule of the list since ADR-0065
         (`written by both systems`, decided from the two `config-diff`), no longer a comparison inside B6; the rules
         of `cups/subscriptions.conf` and the like stay, since they also hold when only the old system changed one.
   - [x] `restore_etc.KNOWN_USER_SETTINGS`: gone (the choices of the installer are written by both systems, and
         the fresh ones stay, ADR-0065).
   - [x] `restore_etc.NM_IGNORED` (`uuid`, `timestamp` of a network profile): the noise of step 5, or gone with the
         comparison.
   - [x] `overrides_default` ("overrides the image default"): an attribute of the line in the whole difference of step
         4, set only where the default changed: `send` records the hash of `/usr/etc/<path>` for every entry `M`,
         and the restore compares it with `/usr/etc` of the running image (agreed 2026-11-28, user; a file of the
         new format, step 8).
   - [x] The entries `D`, "listed, not acted on": the experiment is done (E.20, "The deletions of defaults": a
         deletion lasts, `nsswitch.conf` breaks the system); proposed: shown, not carried out by default, the person's
         choice per entry; nothing to do when the fresh diff has it too (ADR-0062).
   - [x] The entries missing from `etc.tar`: a line of the plan of B6, as before; in the whole difference of
         step 4 a line not explained.
   - Not a rule, stays: `SECRET_WORDS`/`HIDDEN` hide secrets in what is shown.
   **Done 2026-11-28** (7.4, 7.5, 7.6, E.21, E.23; ADR-0063 accepted, ADR-0064 `proposed`). The VM tests are
   updated and wait for step 7.
4. **Shown where the person decides.** Where only the backup exists, the rules: the README of the disk, what is not
   on this disk and why, with sizes (E.22); `install`, the same, next to the large files; a command that prints the
   list of the last capture, and `--json`. Where both sides exist, the whole difference (ADR-0057): `restore system`
   computes it between the backup and the system it is restored onto and shows it before the first question, and
   again as a report after the restore; paths and the attributes that differ for `/etc` and `var`, the accounts by
   name, the kernel arguments and the image as values; each line under the rule that explains it, a line without
   one as not explained, never dropped. The item of the identity (ADR-0061): its default from `same_machine`, what
   the default rests on (the fields that matched), and when to choose the other (the computer of the backup is still
   in use); the files behind it in the detailed output; the wording checked against clig.dev and the installers.
   What this step shows uses one form for each thing, checked against its prior art (ADR-0067, ADR-0068): one format
   of sizes (14 calls of `ui.human_size` and three formats of their own in `check`, `disk` and `install`), one layout
   of a plan (`install` and `restore system` align by hand), and `--json` wherever a plan or the list is shown (now
   only `status` and `list`).
   The parts, each committed when done: (a) one format of sizes and of tables **done 2026-11-29** (ADR-0069,
   `proposed`); (b) the list with sizes in the README, `install` and `smartsnap differences [--json]` **done
   2026-11-29** (ADR-0070, `proposed`); (c) the whole difference before the restore and after it, with every line in
   the progress directory as text and JSON, which is the `--json` of the plan **done 2026-11-29** (7.8, ADR-0071,
   `proposed`); (d) the item of the identity checked against clig.dev and the installers **done 2026-11-29**
   (ADR-0072, `proposed`).
   **Done 2026-11-29** (7.4, 7.8, 8, E.1, E.10, E.11, E.16, E.21, E.22, E.23). The VM tests wait for step 7.
5. **The independent check, T-diff** (9.2, E.20). The comparison shares no code with the list: a manifest of the
   source before the last `send` and one of the target after the restore, both made by the recipe of step 6 (standard
   tools; ADR-0088 amends ADR-0043: no rsync against a copy, which needed a third disk), over `home`, `var` and
   `/etc`, plus the accounts, the kernel arguments and the image. The system also works: the failed units are those
   of a fresh system, the check the VM tests have (ADR-0088; the full set of checks is M15's, 10.7 step 2). Every
   observed difference is a row of the list or of the noise, every row of the list is observed or its condition did
   not hold. **The noise** (what a booted system changes by itself: the journal, caches, `random-seed`) is a separate
   short list, each row narrow (by attribute, not a whole directory) and with its reason, checked by a fresh system
   booted twice without a restore. Neither list is ever rewritten from an observed difference: a test fails on an
   unexplained one, and a person changes a list with a reason.
   **Done 2026-11-30** (`vmtests/tdiff.py`, `vmtests/noise.json`, in `test_restore`; 9.2, E.20; ADR-0089). The
   first run left 31 unexplained lines; four of their seven groups were the restore's own steps that the spec already
   describes and the check did not know (7.6, 7.7, ADR-0065, ADR-0071), one an artefact of the live view; the user
   decided the labels of the relabel and the journal (ADR-0089). `test_restore` then passed with no line.
6. **For M12:** the recipe for the person (Q29, closed by ADR-0088): `find`, `sha256sum`, `getfattr`, sorted, and
   `diff`, for `home` only; in the README of the disk (E.22), made at every savepoint and by a command of the README,
   kept on the disk beside its snapshot. **Done 2026-11-29** (`home_manifest`, 4.2, 5.9, E.2, E.10, E.22); the VM
   runs it with step 5 and step 7.
6a. **From the review of M17** (ADR-0084, ADR-0085), before steps 7 and 8:
   - **F4** (ADR-0085): one function in `blockdev` for the source and the LUKS device of the file system
     holding a path, called by `restore_disk` and `restore_after`. **Done 2026-11-29** (`blockdev.holder_of`, E.21).
   - **F3:** one constant per file of the bundle, imported by the writer and the readers (`bundle`). **Done 2026-11-29**
     (`bundle.FILES`, E.10; the reading of each file through its reader by the golden test comes with step 8).
   - **F5:** one module of storage for the program's own files, with the options of ADR-0079, `allow_nan=False` and
     one field `format`; a file frozen in format 1 (`savepoints.json`) keeps its bytes in format 1. **Done 2026-11-29**
     (`store`, 4.3, E.10) but for the field: `format` in `state.json` and `savepoints.json`, and the sorted keys
     of `savepoints.json`, are written with the new number of step 8.
   - **ADR-0083:** `config.json` written by commands, `config set`, `config_edit` gone; the line of 10.4 step 5 on
     the exclusions of `config.toml` follows. `config.json` through the model and `config_edit` gone: **done 2026-11-29** (5.1, E.3, E.10,
     E.11); `config list` and `config set`: **done 2026-11-29** (5.1, 8, E.10). Step 6a is done; the VM
     tests of step 7 run it.
7. **The VM tests**, all of them, once at the end (E.20). **Done 2026-11-30** (E.20): six passed at once,
   `test_resume` after two fixes of the test; 63.5 GB written.
8. **The new format of the bundle** (ADR-0059). Until this step the writer's test of `test_disk_format` does not
   compare the manifest of the bundle and accepts added files, and no build of M13 is installed on the host. Here:
   the golden files of the new format are recorded beside those of format 1, the readers are tested on both, the
   allowance is removed from the test, and the number is decided against ADR-0039 (the user's). The inputs of the
   writer's test become data of the test itself (E.15), not the recordings of the host in `tests/fixtures/`: the golden
   files freeze the format, not a sample of one system, and the recordings stay free to be updated. Moving this folder to
   `history/changes/` makes the test strict again, so M13 cannot end without this step. The new format also carries what step 6a changes on the disk: `config.json` and the field
   `format` (ADR-0084). The numbers (2026-11-29, user, ADR-0087): one per file, the bundle 2, `state.json` 2, `savepoints.json` 2,
   the marker 1, `config.json` 1; btrbk's names stay `long` (Q32 deferred).
   **Done 2026-11-29** (E.2, E.6, E.12, E.18, 4.3): `tests/fixtures/disk-format-2/` and its frozen inputs
   `disk-format-inputs/`, the readers on both, the allowance of ADR-0059 gone from the test; what is left of the step
   is the move of this folder when M13 ends: moved 2026-11-30.

