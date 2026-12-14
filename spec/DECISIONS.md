# Decision log: index

This file is the index, not the log: each row links to one record under `spec/adr/` (ADR-0001 says why and how,
ADR-0002 the details of how it is kept). The spec says what is true now; a record says why, who decided, what was
rejected and what it replaces. Decisions before the log are in Appendix B, D1-D9 and section 11.

- **New record:** `spec/adr/NNNN-slug.md` with the next free number, front matter first (`id`, `type`, `status`,
  `decision-makers`, `tags`; `revisit-when` for a `proposed` or deferred one), then a row here, in the same commit.
  That commit, and every later one that carries the decision out, ends with the trailer `Decision: ADR-NNNN`.
  A record of type `decision` has a section `## Prior art` before `## More Information` (ADR-0067); one added to an
  accepted record is headed `## Prior art (found after the decision)` and may change later (ADR-0077).
- **Who decides:** `accepted` and `rejected` only on the user's word (`decision-makers: [user]`); a choice of the
  assistant is `proposed` until the user answers (CLAUDE.md).
- **Changing a decision:** a new record that supersedes or amends the old one; in the old one only the status fields
  change. Its body stays as written, except its Confirmation and its prior art found after the decision.
- **Dates and history** come from git: `git log --diff-filter=A --format=%ad -- spec/adr/<file>`; the commits of a
  record: `git log --format='%h %s' --grep='^Decision: ADR-0001$'`.
- **Check:** `tests/test_decisions.py` (with the unit tests); **report:** `tools/decisions.py report`.

| ADR | Title | Type | Status |
|---|---|---|---|
| [0001](adr/0001-decision-log-madr-records-beside-the-spec.md) | A decision log of MADR records beside the spec | decision | accepted |
| [0002](adr/0002-how-the-log-is-kept.md) | How the log is kept: the details chosen while building it | decision | proposed |
| [0003](adr/0003-disk-prefix-defined-once.md) | The disk prefix bazzite_ is defined once, in parsers | decision | accepted |
| [0004](adr/0004-fedora-atomic-desktops-secondary-goal.md) | The Fedora Atomic Desktops are a secondary goal; 2.3 is unchanged | decision | accepted |
| [0005](adr/0005-restore-home-module-deferred.md) | Moving phase B of the home out of restore_system | decision | proposed |
| [0006](adr/0006-one-question-whether-selinux-is-enabled.md) | One function says whether SELinux is enabled | decision | accepted |
| [0007](adr/0007-bazzite-named-only-where-it-means.md) | The word bazzite appears only where it means something | decision | accepted |
| [0008](adr/0008-selinux-commands-in-the-owners-table.md) | restorecon, chcon and selinuxenabled are in the table of owners | decision | accepted |
| [0009](adr/0009-shellcheck-over-the-vm-scripts.md) | shellcheck runs over the shell scripts of the VM tests | decision | accepted |
| [0010](adr/0010-fewer-copies-of-lib-flatpak-in-a-vm-run.md) | Only test_restore copies lib/flatpak in a VM run | decision | accepted |
| [0011](adr/0011-every-reader-of-outside-data-is-fuzzed.md) | Every reader of outside data is fuzzed or exempted with a reason | decision | accepted |
| [0012](adr/0012-readers-of-the-backup-disk-fuzzed.md) | The readers of the backup disk are fuzzed | decision | accepted |
| [0013](adr/0013-best-tool-for-development.md) | Development takes the best tool for the task, in the virtual environment | decision | accepted |
| [0014](adr/0014-hypothesis-property-tests.md) | Property-based tests with Hypothesis in tests/prop | decision | accepted |
| [0015](adr/0015-dependencies-of-the-program.md) | The program may take a pure-Python dependency packed into its file | decision | accepted |
| [0016](adr/0016-three-zones.md) | Three zones with their own rules: the program, development, the disk formats | decision | accepted |
| [0017](adr/0017-mutants-and-fuzz-before-closing-a-milestone.md) | Mutation and fuzzing runs before a milestone is closed | decision | accepted |
| [0018](adr/0018-one-place-for-the-dist-directory.md) | The dist directory of the VM harness is defined once | decision | accepted |
| [0019](adr/0019-digest-of-a-staged-deployment-checked-on-the-host.md) | The digest of a staged deployment is checked on the host | decision | accepted |
| [0020](adr/0020-fuzz-crashes-kept-as-regression-cases.md) | Inputs that crashed a reader are kept as regression cases | decision | accepted |
| [0021](adr/0021-every-script-under-its-linter.md) | Every shell and Python file is under its linter | decision | accepted |
| [0022](adr/0022-mutated-modules-are-those-of-data-safety.md) | The mutated modules are the modules of data safety | decision | accepted |
| [0023](adr/0023-map-of-the-layers-of-checking.md) | A map of the layers of checking in E.15 | decision | accepted |
| [0024](adr/0024-dependency-groups-in-pyproject.md) | The virtual environment is declared in pyproject.toml | decision | accepted |
| [0025](adr/0025-overlays-in-ram-rejected.md) | Overlays of the VM disks in RAM | decision | rejected |
| [0026](adr/0026-compressed-base-images-rejected.md) | Compressed base images of the VMs | decision | rejected |
| [0027](adr/0027-narrower-cache-key-rejected.md) | A narrower key of the cache of the prepared source | decision | rejected |
| [0028](adr/0028-coverage-guided-fuzzing-with-atheris.md) | Coverage-guided fuzzing with Atheris | decision | proposed |
| [0029](adr/0029-oldest-writer-field-not-taken.md) | A field naming the oldest version that wrote a disk | decision | rejected |
| [0030](adr/0030-openssf-scorecard-not-taken.md) | OpenSSF Scorecard | decision | rejected |
| [0031](adr/0031-provenance-of-the-decisions-of-the-spec.md) | Decisions of the spec without the mark of the user | finding | proposed |
| [0032](adr/0032-test-files-by-zone.md) | The test files are assigned to the zones, and counted by zone | decision | accepted |
| [0033](adr/0033-zones-by-rule-exceptions-next-to-the-rule.md) | The zone of a test file comes from a rule; exceptions stay next to their rule | decision | accepted |
| [0034](adr/0034-golden-files-frozen.md) | The golden files of a format are frozen, and the user sees them once | decision | accepted |
| [0035](adr/0035-report-of-spec-unread-by-tests-not-taken.md) | A report of the sections of the spec that no test reads | decision | rejected |
| [0036](adr/0036-vision-backup-and-restore-of-the-working-state.md) | smartsnap backs up and restores the working state; btrbk and the system's tools are its engines | decision | accepted |
| [0037](adr/0037-the-flagships.md) | Bazzite, Silverblue and Kinoite are supported; other images get a warning | decision | accepted |
| [0038](adr/0038-where-and-how-an-untested-image-is-warned-about.md) | Where and how an image that is not a flagship is warned about | decision | accepted |
| [0039](adr/0039-neutral-layout-of-the-backup-disk.md) | The snapshots on the backup disk go under snapshots/<subvolume>, not bazzite_<subvolume> | decision | accepted |
| [0040](adr/0040-the-image-in-list.md) | How `list` shows the image of each snapshot | decision | accepted |
| [0041](adr/0041-a-real-restore-of-the-working-machine.md) | One supervised real restore of the working machine | decision | accepted |
| [0042](adr/0042-the-restored-system-is-the-old-one-except-one-list.md) | The restored system is the old one, except one list of differences | decision | accepted |
| [0043](adr/0043-how-the-list-of-differences-is-made-and-checked.md) | How the list of differences is made and checked | decision | accepted |
| [0044](adr/0044-the-spec-for-an-agent-defects-rules-experiments.md) | The spec for an agent: defects fixed, two rules, the rest as experiments | decision | accepted |
| [0045](adr/0045-experiment-a-smaller-mandatory-read.md) | Experiment H1, a smaller mandatory read | experiment | accepted |
| [0046](adr/0046-experiment-no-history-in-the-mandatory-read.md) | Experiment H2, no chronicles or closed items in the mandatory read | experiment | accepted |
| [0047](adr/0047-experiment-each-module-points-to-its-note.md) | Experiment H6, each module names its note, with a test | experiment | accepted |
| [0048](adr/0048-experiment-a-milestone-as-one-change-folder.md) | Experiment H3, M13 as one folder of a change | experiment | accepted |
| [0049](adr/0049-experiment-evidence-outside-the-spec.md) | Experiment H4, the evidence outside the spec (deferred) | experiment | proposed |
| [0050](adr/0050-experiment-notes-as-contracts.md) | Experiment H5, notes as contracts, not as retellings of the code (deferred) | experiment | proposed |
| [0051](adr/0051-experiment-a-hook-that-reminds-of-the-note.md) | Experiment H7, a hook that reminds of the note of a module (deferred) | experiment | proposed |
| [0052](adr/0052-experiment-a-strict-gate-on-tested-sections.md) | Experiment H9, a commit that changes a section read by a test needs an accepted record (deferred) | experiment | proposed |
| [0053](adr/0053-experiment-marks-of-assumed-facts.md) | Experiment H10, a mark for assumed facts and a report of them (deferred) | experiment | proposed |
| [0054](adr/0054-no-rule-to-read-the-spec-with-read.md) | No rule that the agent reads the spec with the Read tool | decision | accepted |
| [0055](adr/0055-accepted-records-are-sealed-by-git.md) | An accepted record stays as it was accepted; git is the seal | decision | accepted |
| [0056](adr/0056-h6-pointers-were-already-in-place.md) | H6 was measured with its pointers already in place | finding | proposed |
| [0057](adr/0057-the-difference-shown-whole-the-list-labels-it.md) | The difference is shown whole, as the system gives it; the list labels it | decision | accepted |
| [0058](adr/0058-the-layout-of-a-folder-of-a-change.md) | The layout of a folder of a change | decision | accepted |
| [0059](adr/0059-the-bundle-may-differ-from-format-1-while-m13-runs.md) | While M13 runs, the bundle may differ from format 1; the new format is recorded once, at its end | decision | accepted |
| [0060](adr/0060-details-of-the-first-list-of-differences.md) | Details of the first list of differences | decision | accepted |
| [0061](adr/0061-one-same-machine-and-one-question-of-identity.md) | One definition of the same machine, and one question of the identity of the computer | decision | accepted |
| [0062](adr/0062-what-the-observation-of-installations-changed.md) | What the observation of installations changed | decision | accepted |
| [0063](adr/0063-the-password-and-var-of-the-restore-by-the-list.md) | The password of the user and the way `var` is built, in the restore by the list | decision | accepted |
| [0064](adr/0064-the-question-of-identity-and-the-rules-of-etc-of-step-3.md) | The choices of step 3 of M13: the identity, the rules, the accounts, `var`, SELinux | decision | accepted |
| [0065](adr/0065-a-file-written-by-both-systems-stays-the-fresh-one.md) | A file of `/etc` written by both systems stays the fresh one, as a rule of the list | decision | accepted |
| [0066](adr/0066-the-receiving-system-keeps-booting.md) | The restore does not break the boot or the stability of the receiving system | decision | accepted |
| [0067](adr/0067-a-behaviour-written-instead-of-a-dependency-has-its-prior-art.md) | A behaviour written instead of a dependency has its prior art | decision | accepted |
| [0068](adr/0068-the-output-of-the-command-line-checked-against-practice.md) | The output of the command line checked against practice, in step 4 of M13 and in M16 | decision | accepted |
| [0069](adr/0069-one-format-of-sizes-and-one-way-of-aligning-columns.md) | One format of sizes and one way of aligning columns | decision | accepted |
| [0070](adr/0070-the-list-shown-where-only-the-backup-exists.md) | The list of differences shown where only the backup exists, with sizes | decision | accepted |
| [0071](adr/0071-the-whole-difference-before-and-after-the-restore.md) | The whole difference before and after the restore, and how it is shown | decision | accepted |
| [0072](adr/0072-the-wording-of-the-item-of-the-identity.md) | The wording of the item of the identity, checked against its prior art | decision | accepted |
| [0073](adr/0073-the-inventory-of-prior-art.md) | The inventory of prior art, a milestone of its own | decision | accepted |
| [0074](adr/0074-the-two-axes-of-the-inventory.md) | The two axes of the inventory, and the architecture in it | decision | accepted |
| [0075](adr/0075-the-rules-of-the-inventory-checked-against-their-prior-art.md) | The rules of the inventory checked against their prior art | decision | accepted |
| [0076](adr/0076-the-sources-of-the-modules-kept-in-e10.md) | The sources of the modules kept in one file of data, with a test that fails on an empty one | decision | accepted |
| [0077](adr/0077-where-the-prior-art-of-a-decision-is-kept.md) | Every decision record has its prior art; one found later says so | decision | accepted |
| [0078](adr/0078-the-forms-of-the-machine-readable-parts-of-the-spec.md) | The forms of the machine-readable parts of the spec, by which side holds the fact | decision | superseded |
| [0079](adr/0079-formats-for-the-parser-not-for-a-person.md) | The project's own data is written for the parser, not for a person | decision | accepted |
| [0080](adr/0080-the-text-of-the-long-questions-out-of-the-mandatory-read.md) | The text of the long open questions out of the mandatory read | decision | accepted |
| [0081](adr/0081-the-questions-out-of-the-mandatory-read.md) | The questions, all of them, out of the mandatory read | decision | accepted |
| [0082](adr/0082-a-session-starts-knowing-what-is-open.md) | A session starts knowing what is open, by number | decision | accepted |
| [0083](adr/0083-the-configuration-an-inner-file-changed-by-commands.md) | The configuration is an inner JSON file, changed only by commands | decision | accepted |
| [0084](adr/0084-the-rewrites-of-the-review-placed-in-m13-and-m18.md) | The rewrites of the review of M17: the formats in the new format of M13, the policies in M18 | decision | accepted |
| [0085](adr/0085-the-order-of-the-other-rewrites-of-the-review.md) | Where the other rewrites of the review of M17 go | decision | accepted |
| [0086](adr/0086-names-put-aside-in-local-time-with-its-offset.md) | A name put aside carries the local time with its offset, as btrbk's `long-iso` | decision | accepted |
| [0087](adr/0087-each-file-of-the-disk-takes-its-own-next-number.md) | The new format of M13 is a number per file; btrbk's names wait | decision | accepted |
| [0088](adr/0088-a-manifest-of-standard-tools-for-the-person-and-for-t-diff.md) | One manifest of standard tools, for the person (Q29) and for T-diff | decision | accepted |
| [0089](adr/0089-labels-by-the-policy-and-the-journal-recreated-after-a-restore.md) | After a restore, labels are the policy's and the journal is a new file | decision | accepted |
| [0090](adr/0090-a-second-source-without-the-images-flatpaks.md) | A second cached source without the image's Flatpaks, for the scenarios that keep lib/flatpak | decision | accepted |
| [0091](adr/0091-what-the-program-needs-of-a-system-derived-and-checked.md) | What the program needs of a system is derived from the code and checked against each system's record | decision | accepted |
| [0092](adr/0092-the-versions-of-the-interpreters-what-is-checked-and-what-is-not.md) | The versions of the languages the program runs on: why, what is checked and what is not | decision | accepted |
| [0093](adr/0093-the-progress-of-a-long-transfer.md) | The progress of a long transfer, counted beside the stream, not in it | decision | accepted |
| [0094](adr/0094-the-text-of-the-notifications.md) | A failure is named in words, and its body is the program's own lines of that run | decision | accepted |
| [0095](adr/0095-quiet-verbose-and-where-warnings-go.md) | No `--quiet` yet; `--verbose` as it is; every warning on stderr through one function | decision | accepted |
| [0096](adr/0096-the-name-of-the-program-in-one-place.md) | The name of the program in one place; the internal names neutral | decision | accepted |
| [0097](adr/0097-format-1-is-not-read.md) | Format 1 of the bundle, the labels and the state is not read | decision | accepted |
| [0098](adr/0098-golden-files-are-frozen-from-the-last-rename.md) | The golden files are frozen from the last rename of the program | decision | accepted |
| [0099](adr/0099-experiment-the-order-of-work-derived-from-links.md) | Experiment, the order of work derived from links in the plan | experiment | accepted |
| [0100](adr/0100-m12-waits-for-m15.md) | The real restore of the working machine waits for the check and the way back | decision | accepted |
| [0101](adr/0101-the-form-of-the-file-of-the-owners.md) | The form of the file of the owners, and what is mutated | decision | accepted |
| [0102](adr/0102-greenboot-rolls-back-once-the-bootc-directory-exists.md) | greenboot rolls back on Bazzite 44 once /sysroot/ostree/bootc exists | finding | accepted |
| [0103](adr/0103-the-way-back-from-a-failed-boot-is-greenboots-own.md) | The way back from a failed boot is greenboot's own | decision | accepted |
| [0104](adr/0104-how-the-stock-rollback-of-this-family-fails.md) | How the stock rollback of this family fails | finding | accepted |
| [0105](adr/0105-end-to-end-and-upstream-first.md) | The program checks the result of what it does, and does not work around the defects of others' code | decision | accepted |
| [0106](adr/0106-the-way-back-of-a-restore-four-rules.md) | The way back of a restore: four rules | decision | accepted |
| [0107](adr/0107-a-pinned-copy-made-before-the-restore-stays-clean.md) | A pinned copy of the deployment, made before the restore, stays clean and boots | finding | accepted |
| [0108](adr/0108-the-checks-of-a-restored-system-and-the-form-of-the-way-back.md) | The checks of a restored system, and the form of the way back | decision | accepted |
| [0109](adr/0109-what-the-program-does-by-itself-is-judged-by-what-happened.md) | What the program does by itself is judged by what happened | decision | accepted |
| [0110](adr/0110-the-units-in-etc-and-a-file-that-holds-the-backups.md) | The units are in /etc, and a file in /run holds the backups | decision | accepted |
| [0111](adr/0111-how-a-stopped-timer-and-an-old-backup-are-said.md) | How a stopped timer and an old backup are said | decision | accepted |
| [0112](adr/0112-the-restore-waits-for-a-change-the-system-makes.md) | How the restore waits for a change the system makes by itself | decision | accepted |
| [0113](adr/0113-what-a-decision-assumes-of-the-system-is-written-and-checked.md) | What a decision assumes of the system is written down and checked | decision | accepted |
| [0114](adr/0114-the-vm-tests-answer-the-questions-by-their-text.md) | The VM tests answer the questions of the program by their text, not by their order | decision | accepted |
| [0115](adr/0115-a-step-that-grows-with-the-data-shows-that-it-runs.md) | A step whose length grows with the person's data shows that it runs | decision | accepted |
| [0116](adr/0116-the-text-of-a-restore-is-kept.md) | The text of a restore is kept in the pool | decision | accepted |
| [0117](adr/0117-a-black-box-volume-keeps-the-restore-history-over-a-reinstall.md) | A black box volume keeps the history of a restore over a reinstall | decision | accepted |
| [0118](adr/0118-the-continuation-is-written-before-the-copy-of-a0.md) | The entry of the continuation is written before the copy of A0, and a finished restore says so | decision | accepted |
| [0119](adr/0119-a-restore-that-will-not-be-continued-is-abandoned-by-a-command.md) | A restore that will not be continued is abandoned by a command | decision | accepted |
| [0120](adr/0120-dead-ends-of-the-restore-are-found-by-sweeps-on-the-doubles.md) | The dead ends of a restore are found by sweeps on the doubles, and its graph is made from them | decision | accepted |
| [0121](adr/0121-a-step-whose-result-the-system-names-records-what-it-knew-first.md) | A step whose result the system names records what it knew before the command, and finds its result in the world | decision | accepted |
| [0122](adr/0122-a-copy-is-adopted-only-when-it-is-the-one-candidate.md) | A copy found after a crash is adopted only when it is the one candidate | decision | accepted |
| [0123](adr/0123-a-failed-read-is-not-an-empty-answer.md) | A failed read is not an empty answer: absence is told from failure, and a failure stops the step | decision | accepted |
| [0124](adr/0124-an-earlier-build-of-the-program-is-not-supported.md) | What an earlier build of the program wrote or did is not supported | decision | accepted |
| [0125](adr/0125-what-the-doubles-cannot-show-is-a-list-in-the-spec.md) | What the doubles cannot show is a list in the spec, and a test checks that its VM tests exist | decision | accepted |
| [0126](adr/0126-the-black-box-is-found-by-label-or-by-path-and-never-guessed.md) | The black box is found by its label or by a path, two volumes are refused, and a VM test covers it | decision | accepted |
| [0127](adr/0127-a-hangup-or-a-terminate-ends-the-run-as-an-exit-with-its-cleanup.md) | A hangup or a terminate ends the run as an exit, so that its cleanup runs | decision | accepted |
| [0128](adr/0128-the-black-box-label-is-short-enough-for-the-file-systems-of-a-stick.md) | The label of the black box is `atom-box`, short enough for the file systems of a stick, and compared without case | decision | accepted |
| [0129](adr/0129-a-write-of-data-names-its-size-against-the-free-space-and-a-full-disk-is-said-so.md) | A write of data names its size against the free space before it begins, and a full disk is said so | decision | accepted |
| [0130](adr/0130-a-refusal-in-the-terminal-of-the-continuation-ends-with-words-and-waits-for-enter.md) | A refusal in the terminal of the continuation ends with words and waits for Enter | decision | accepted |
| [0131](adr/0131-removing-the-last-disk-offers-to-stop-the-timers.md) | Removing the last disk offers to stop the timers | decision | accepted |
| [0132](adr/0132-one-apply-and-the-scenario-chosen-at-the-start-of-a-restore.md) | One `Apply?` and the scenario chosen at the start of a restore | decision | accepted |
| [0133](adr/0133-the-first-question-of-a-restore-is-the-go-ahead-and-the-reboots-follow.md) | The first question of a restore is the go-ahead, and the reboots follow it | decision | proposed |
| [0134](adr/0134-a-yes-no-question-shows-y-n-with-no-default.md) | A yes/no question shows `[y/n]` and has no default | decision | proposed |
| [0135](adr/0135-the-receive-of-home-says-about-how-much-is-left.md) | The receive of `home` says about how much is left | decision | proposed |
| [0136](adr/0136-steam-manifests-of-excluded-games-are-dropped-at-the-restore.md) | The Steam manifests of excluded games are dropped at the restore | decision | accepted |
| [0137](adr/0137-the-stages-of-publication-and-testing.md) | The program goes out in stages, each with its exit written beforehand | decision | accepted |
| [0138](adr/0138-every-big-write-has-a-row-that-says-how-a-full-disk-is-told.md) | Every command that writes much has a row that says how a full disk is told | decision | accepted |
| [0139](adr/0139-what-runs-in-a-dry-run-is-a-list-of-reading-commands.md) | What runs in a dry run is a list of reading commands | decision | accepted |
| [0140](adr/0140-what-changes-what-the-system-boots-from-is-mutation-tested.md) | The modules that change what the system boots from are mutation tested | decision | accepted |
| [0141](adr/0141-disk-adopt-and-disk-remove-ask-yes-or-no.md) | `disk adopt` and `disk remove` ask yes or no, and `disk adopt` says what another system loses | decision | accepted |
| [0142](adr/0142-the-program-says-that-nothing-sends-by-itself.md) | The program says that nothing sends by itself | decision | accepted |
| [0143](adr/0143-a-build-names-its-commit-and-install-says-which-replaces-which.md) | A build names its commit, and `install` says which replaces which | decision | accepted |
| [0144](adr/0144-a-lock-held-by-a-stopped-command-says-so.md) | A lock held by a stopped command says so | decision | accepted |
| [0145](adr/0145-status-and-config-set-say-what-black-box-is-found.md) | `status` and `config set` say what black box is found | decision | accepted |
| [0146](adr/0146-the-history-of-commands-goes-to-the-journal-and-to-the-disk.md) | the history of commands goes to the journal and from there to the disk | decision | accepted |
| [0147](adr/0147-the-black-box-gets-the-history-as-it-is-written.md) | the black box gets the history as it is written | decision | accepted |
| [0148](adr/0148-exclude-remove-is-the-reverse-of-exclude-add.md) | `exclude remove` is the reverse of `exclude add` | decision | accepted |
| [0149](adr/0149-a-send-that-starts-by-itself-says-that-it-has-begun.md) | A `send` that starts by itself says that it has begun | decision | accepted |
| [0150](adr/0150-a-big-file-that-the-black-box-has-is-not-copied-again.md) | A big file that the black box has is not copied again | decision | proposed |
| [0151](adr/0151-the-log-of-a-restore-says-when.md) | The log of a restore says when | decision | accepted |
| [0152](adr/0152-the-history-says-that-a-run-restarts-and-keeps-what-it-needs.md) | The history says that a run restarts, and keeps the fields it needs | decision | proposed |
| [0153](adr/0153-what-was-typed-before-a-question-is-dropped.md) | What was typed before a question is dropped | decision | proposed |
| [0154](adr/0154-a-stick-the-program-mounts-is-the-persons.md) | A stick that the program mounts is the person's | decision | proposed |
| [0155](adr/0155-the-difference-files-are-smaller-and-have-a-summary.md) | The difference files are smaller, have a summary, and are packed in the black box | decision | proposed |
