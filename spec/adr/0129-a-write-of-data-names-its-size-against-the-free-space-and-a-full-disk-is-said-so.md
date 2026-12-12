---
id: ADR-0129
type: decision
status: accepted
decision-makers: [user]
tags: [restore, safety, space, policy]
revisit-when: the first restore that stops for want of space after this has been built; or a file system on which the free space the check reads is far from what a write can use
---

# ADR-0129: A write of data names its size against the free space before it begins, and a full disk is said so

## Context and Problem Statement

The user asked (2026-12-12, on the B1 check that the spec lacks) for every place where data is written to be examined,
to see where a lack of space is already met and where it is not, since no single policy exists. The audit of
`src/smartsnap` (2026-12-12, by the commands passed with `mutating=True`, `atomic_write`, and a search for `statvfs`
and `ENOSPC`) found:

| Operation | Size | Checked before | At a failure for want of space |
|---|---|---|---|
| B1 `btrfs send \| receive` of `home` (`restore_system.py`) | hundreds of GB | **no** | raw stderr of btrfs; the unfinished subvolume stays and the next run moves it aside (`.interrupted.<time>`, D7), so its space is not freed |
| B7 receive of `var` (`restore_var.py`) | tens of GB | yes: the size of the backup's `var` (`du -sb`) against the free space of the pool, in the plan (`restore_var.py`) | as B1 |
| C2 `flatpak install` (`restore_after.py`) | tens of GB | no | the message of flatpak |
| A3 `rpm-ostree rebase`, `rpm-ostree install` (`restore_os.py`) | GB in the ostree repository | no | the message of rpm-ostree |
| A0 `ostree admin deploy`, A5 (`wayback.py`) | hundreds of MB in `/boot`, a separate 2 GiB partition | no | the message of ostree |
| `restore path` `cp -a` (`restore_path.py`) | any | no | **told**: where the previous version is and what to remove |
| `--nocow` copy (`exclude.py`) | any | **yes**: `copy_bytes * 1.1` against the free space, before it begins | not started |
| `cp -a /etc` (`restore_etc.py`) | MB | no (not needed) | |
| `state.json`, `run.log`, the black box (`atomic_write`) | KB | no | the old file stays (temporary file, then rename); a step is repeated after a restart |
| `btrbk run`, the backup itself (`send.py`) | any | by btrbk; afterwards `check.py` warns of a small free space | btrbk |

Nothing in `src/` recognises "no space left": a failed command is a `Failure` with the last line of its stderr, so the
person sees the cause only when the tool names it.

## Decision Outcome

Decided by the user on 2026-12-12 ("да" to the explained record, with the recommendations for the size of `home`, the reserve and the threshold, after the questions on the owner of the check and on the standard tools); the wording is the assistant's.

1. **Nothing is built where a standard way exists.** The free space is read by `context.fs_usage` (`statvfs`, the
   standard call every example below uses), and a failure for want of space is known by `errno.ENOSPC` or the text
   `No space left on device`. Only two small things are added to `context` and `runner`: `RESERVE` with
   `shortage(ctx, path, need)` beside `fs_usage` (the line of item 2 or None), and the recognition of item 4 where
   `runner` makes a `Failure` of a failed command. No new module. The one `statvfs` outside `fs_usage`, in
   `exclude.py` (it reads the real path, not `ctx.host`, so a double does not replace it), becomes a call of
   `shortage`. `check.py`'s warning limits (`min_free_pool_gib`, a setting of a monitor) are another question.
2. **Only a step that no tool checks gets a check of ours**: B1 (`btrfs send | receive`), B7 (it has one), `restore
   path` (`cp -a`) and the `--nocow` copy (it has one). The plan names the size and the free space of the file
   system of the target path (not `/`: the Flatpak report below), and when the size is more than the free space
   less the reserve of item 3 it is **not offered for a yes**: exit 3, nothing changed, the line says how much to
   free. The steps whose tools refuse by themselves (`rpm-ostree`, `ostree admin` against its repository floor,
   `flatpak`, which says `Not enough disk space`) get no estimate of ours: the refusal is told by item 4. `/boot`
   (2 GiB, a deployment of A0 and A5 writes there): whether `ostree` checks it was not found; no estimate is made
   up, and the first failure there is told by item 4.
3. **A reserve is kept** (as `additional_free_space` of borg): 1 GiB of the pool stays free, so that the state, the
   log and the way to free space (a `btrfs subvolume delete`) still work. A constant, not a setting.
4. **A failure for want of space is recognised and said so**, where `runner` makes a `Failure`: `ENOSPC` of an
   `OSError` or `No space left on device` in the stderr adds `ran out of space on <path>` and the free space
   then. The state is as the step left it (a step not recorded is repeated, 7.2); the line names what to free.
   Reason: the check of item 2 is an estimate, and on btrfs the free space that `statvfs` gives can differ from
   what a write can use, in both directions, for example when the metadata is full (the prior art below), so a
   refusal at the plan cannot replace the recognition after a failure.
5. **An unfinished receive of the program's own is deleted, as btrbk does, and told.** At the plan of B1 (and of B7)
   the program looks for the subvolume it would receive into: when it exists, has no `Received UUID` and the state
   records the step as begun and not done, it is the program's own incomplete object, not data of the person and not
   the previous state that D7 protects; the plan names its path and size, and the step deletes it
   (`btrfs subvolume delete`) before the check of item 2, so that its space counts as free. Three conditions, all
   of them: the path is the one the step itself names, there is no `Received UUID`, and the state says begun and not
   done. When the deletion fails (a full file system may refuse it), the old way stays: the subvolume is moved aside
   (`.interrupted.<time>`) and the line gives its path, size and the command that removes it. **D7 is amended in
   `00-core.md`**: "nothing is deleted automatically, except its own unfinished receive, named in the plan". Decided in favour of btrbk's practice by the user (2026-12-12: "btrbk are not fools, I trust their instinct"). The incomplete subvolume
   is not readable as a backup: the files are cut and the attributes of directories are set at the end of the stream.
6. **What is not covered**: the backup (`btrbk run`) keeps its own ways, and `check.py` warns of a small free space
   already; a power cut or a kill stops a write at any point and the rerun takes it (7.2).

### Consequences

- B1 stops being the one large operation that begins without a word about space; a person who has 40 GiB free and a
  100 GiB `home` is told after the plan and before the copy, with the number. The steps of other tools are not
  estimated: when one of them fails for want of space, the line says so instead of the bare message.
- The `du -sb` of B1 takes time on a big `home` (B7 shows it takes minutes for `var`); the plan shows a progress
  line, and the time is paid once per run of the step.
- `exclude.py` and `restore_var.py` call `context.shortage`; no new module and no new row in E.10 (`context` is imported by
  both already).
- The messages of item 4 are only as good as the text of the tools: a tool that says nothing of space leaves the
  generic line.

### Confirmation

`tests/test_context.py::ShortageTests` (the need against the free space with the reserve, the unknown, what is regained),
`tests/test_runner.py::RunnerTests` (the hint on a full disk, in `run` and `pipe`, and none on another failure),
`tests/test_restore_system.py::PhaseBTests` (B1 refused before the yes with nothing changed; the own unfinished receive
deleted and named; one that cannot be deleted moved aside with the command said), `tests/test_restore_path.py::RoomTests`
(a copy from another file system that does not fit is refused; one on the same file system is not measured),
`tests/test_restore_var.py` (B7 with the same text), `tools/graph.py dead-ends` (174 points, none). `vmtests/test_full_pool.py::FullPoolTest` (2026-12-12, 317 s): the plan of B1 refuses on a real pool with 300 MiB free and goes on
when it is freed. Pending: the real text of `btrfs receive` for want of space and whether `btrfs subvolume delete` of an
unfinished receive works on a full file system (E.20, the row "full pool").

## What it assumes of the system

- That `statvfs` of the path gives the free space of the file system that a write there uses: standard (statvfs(3)),
  used by `context.usage` on the pool since M3; **not checked** on a recorded system for the case of btrfs with full
  metadata; the prior art reports a gap.
- That `btrfs receive` and `cp` report a lack of space with `No space left on device` in stderr: from the reports
  of btrbk and btrfs below; **not checked** on a recorded system (a VM with a small disk would show it).
- That `/boot` is a separate file system of 2 GiB on Bazzite: seen on the recorded systems in `lsblk` of the VM
  bases, **not rechecked here**.
- That the removal of an unfinished receive needs no space: a `btrfs subvolume delete` of a subvolume is a
  metadata change that needs a little; the borg documents say the same of deleting archives. Not checked.

## Prior art

- Why: supporting; how: prior art, searched 2026-12-12 (the sources are the pages the search returned, not the source
  code, and the constants are those of old patches).
- **pacman** (`lib/libalpm/diskspace.c`, `CheckSpace`): before the transaction, for each mount point, the blocks it
  needs against the blocks free; it aborts with `Partition / too full: N blocks needed, M blocks free`, with a
  cushion (a 2010 patch: the least of 5% of the capacity and 20 MiB, not rechecked in the present source);
  documented as approximate; it can be switched off. Over-estimates on ZFS, where every file is rounded up to the
  128 KB block
  ([FS#45070](https://bugs.archlinux.org/task/45070), [the cushion patch](https://lists.archlinux.org/archives/list/pacman-dev@lists.archlinux.org/message/S2O3JKCKBBV65YQB3UTFY6I4TYYHCEHQ/)).
  Taken: a check per file system before anything is written, a cushion, the shortage named. Not taken: the sum
  of the sizes of files rounded to blocks (we have a subvolume, not a list of files), a switch off.
- **dnf and rpm** (`Disk Requirements`): after the transaction test, `At least 29MB more space needed on the /boot
  filesystem`, per file system, computed from the block size and the free blocks; approximate (scriptlets, logs and
  the database are not counted); overridden by `--ignoresize` (rpm) or `diskspacecheck=0` (yum)
  ([Red Hat solution](https://access.redhat.com/solutions/3140401), [bug 1328151](https://bugzilla.redhat.com/show_bug.cgi?id=1328151)).
  Taken: the shortage per file system, `/boot` counted on its own. Not taken: the override (the restore refuses and
  says how much; a person who thinks the number is wrong can free less and run again only by freeing more, or
  uses `--abandon`).
- **ostree** (`core.min-free-space-percent`, `core.min-free-space-size` of the repository, 3% and a size limit by
  default; not enforced for metadata objects): a pull is refused when the free space would fall under the floor, with
  `min-free-space-percent '3%' would be exceeded`
  ([the manual](https://ostreedev.github.io/ostree/man/ostree.repo-config.html),
  [a Fedora report](https://discussion.fedoraproject.org/t/get-rid-of-the-min-free-space-percent-3-would-be-exceeded-error-in-rpm-ostree/36631)).
  Taken: a floor, not a bare "is there enough": the reserve of item 3. Nothing said of `/boot` was found.
- **Flatpak** (`app/flatpak-cli-transaction.c`, `Not enough disk space to complete this operation`): the check can
  still end with 0 B free
  ([#3188](https://github.com/flatpak/flatpak/issues/3188)), and a report asks whether it looks at the wrong file
  system, `/` with a separate `/var` ([#3813](https://github.com/flatpak/flatpak/issues/3813)). Taken: the file
  system is the one of the path written to, said in the line (item 2); an estimate does not replace the recognition of
  the failure (item 5).
- **borg** (`additional_free_space`, quickstart): the repository keeps a reserve (2 GiB recommended) so that a
  full one can still be cleaned; it says the mechanism is not proof against a wrong `statvfs`, other writers or
  quotas; a negative value switches it off
  ([quickstart](https://borgbackup.readthedocs.io/en/stable/quickstart.html), [#6066](https://github.com/borgbackup/borg/issues/6066)).
  Taken: the reserve, for the same reason (the way out of a full disk must still work).
- **btrfs**: `statvfs` free space may differ from what is usable, in both directions; `btrfs filesystem usage`
  shows `Free (estimated)`; a filesystem with hundreds of GiB free ended in ENOSPC because the metadata was full
  ([the manual](https://btrfs.readthedocs.io/en/latest/btrfs-filesystem.html), [a thread](https://lore.kernel.org/linux-btrfs/87ilw0v2rj.fsf@vps.thesusis.net/T/)).
  Taken: `statvfs` is the estimate, and the recognition of the failure carries what it cannot see. Not taken: reading
  `btrfs filesystem usage` (a second source of the number; a possible refinement). `btrfs send` has a patch that
  reports the data size for progress (`-s`, in a patch thread; not confirmed in the installed version); not used.
- **btrbk**: in a log of 0.32.6 a receive that ran out of space was followed by the deletion of the partial target
  and `Target … aborted` ([an issue](https://github.com/digint/btrbk/issues/458) and a user's log); another
  report of 0.26.1 says it warned that the cleanup was skipped. Taken: the failure is told with its state. Not
  taken: the deletion by the program (item 6; D7).
- **restic, Time Machine, `rsync`**: searched, nothing found for their policies on space; named as not found.

## More Information

- Related: ADR-0014 (rerun), ADR-0066 (the restore never leaves the system unable to work), ADR-0113 (assumptions),
  ADR-0120 (the sweeps), D7. The code comes after the decision.
