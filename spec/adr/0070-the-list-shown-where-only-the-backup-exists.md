---
id: ADR-0070
type: decision
status: accepted
decision-makers: [user]
tags: [program, cli]
revisit-when: a person reads the list on a lost machine and misses what they needed
---

# ADR-0070: The list of differences shown where only the backup exists, with sizes

## Context and Problem Statement

Step 4 of M13: where only the backup exists, the rules are shown, "the README of the disk, what is not on this disk
and why, with sizes; `install`, the same, next to the large files; a command that prints the list of the last capture,
and `--json`". The user decided (2026-11-29) which rows are measured: the nested subvolumes and the rules of `var`,
by allocated blocks as `du` counts them. The rest of the form was chosen by the assistant (AFK, 2026-11-29) and accepted by the user on 2026-12-12 ("да").

## Decision Outcome

- **Measured at every capture** (`differences.measure`, the user's answer): each rule of `var` by the paths its
  patterns find in the live `/var`, each nested subvolume, with `fstree.allocated` (allocated blocks, a hard link once,
  not below another device); not the mount point of another subvolume (`home` in `var`, whose size is its own
  subvolume's); the rules of `/etc` and of the kernel arguments are not measured.
- **The bundle keeps its extents.** The sizes change with nearly every capture, so the bundle is written again nearly
  every time; a file whose sha256 did not change is a hard link to the old one (E.1), and `etc.tar` is not written
  anew.
- **One text of the list**, `differences.lines`: a heading per group (excluded by you; subvolumes of other programs;
  `/var`, `/etc`, the kernel arguments, "the new system's own is kept"), a row per line, the size right-aligned where
  measured, the largest first, three paths of a rule and the count of the rest, the condition of `unless`; the reasons
  under the rows when asked.
- **The README** ends with the list, with the reasons: it is read when the machine is lost, and the reason is what the
  person cannot look up then. `send` copies `differences.json` to `atom-restore/` on the disk (no secret in it).
- **`install`** shows the subvolumes and the rules of `var` with their sizes, and the rules of `/etc` and of the
  kernel arguments as one line with their count: there the person decides what to exclude.
- **`atom-restore differences [--json]`** (section 8, "inspect"): the list of the last capture, with the reasons; `--json`
  prints the file. It reads `/var/home/.atom-restore/capture/differences.json`, so it runs as root on the backed-up
  system; on a lost machine the README holds the same list. No `--backup-root` for now.
- The path of the bundle moved to `render.BUNDLE_DIR`, so that `differences` can name it without importing `capture`.

### Confirmation

`tests/test_differences.py` (`Sizes`, `Lines`, `Command`, `FuzzTests`), `tests/test_fstree.py::AllocatedTests`,
`tests/test_capture.py::WriteBundleTests.test_an_unchanged_file_is_a_hard_link_to_the_old_one`,
`tests/test_install.py::NotRestoredTests`, `tests/test_send.py::RefreshTests.test_the_readme_is_written_for_this_disk`,
`tests/test_spec.py::DiskReadmeContract`.

## Prior art

- `du -sx` (GNU coreutils): allocated blocks, a hard link counted once, one file system. Taken: the measure.
- dust and `du -h | sort -h`: the largest first. Taken: the order inside a group.
- `git status`: a heading per kind ("Untracked files:", "Ignored files:" with `--ignored`), the paths under it.
  Taken: the headings with a colon and the rows under them.
- borg (`--list` marks an excluded item `x`) and restic: neither sums the bytes of what was left out, and no backup
  tool found shows the size of what a restore will not bring back. None found for that part.

## More Information

ADR-0057, ADR-0067, ADR-0068, ADR-0069, E.1, E.11, E.16, E.22, E.23, section 8, 10.5 step 4.
