---
id: ADR-0088
type: decision
status: accepted
decision-makers: [user]
tags: [restore, testing, data-safety]
amends: [ADR-0043]
---

# ADR-0088: One manifest of standard tools, for the person (Q29) and for T-diff

## Context and Problem Statement

Q29 asks for a check of a restore that does not trust smartsnap: (a) `smartsnap verify`, which is not independent;
(b) a recipe of standard tools in the README of the disk (E.22); (c) nothing. ADR-0043 compares, in T-diff, with
`rsync -n -a -HAX --checksum --itemize-changes` against a copy of the source kept apart from the backup, and leaves
the recipe of the person to `bsdtar --format=mtree`. Found on 2026-11-29: Bazzite has neither `bsdtar` nor `mtree`,
and nothing is layered on the image (2.1); it has `find`, `sort`, `sha256sum`, `getfattr` and `diff`. The copy that
rsync needs is a third virtual disk of the VM, gigabytes written on the host's SSD at every new cache of the source
(`lib/flatpak` alone is 7 GB). ADR-0043 also asks for a set of checks that the restored system works, named in E.20;
the VM tests already compare the failed units with those of a fresh system (E.19, E.20), and M15 step 2 is to decide
the checks of the boot and of the work.

## Considered Options

1. For Q29: (a), (b) or (c).
2. For T-diff: rsync against a copy on a third disk (ADR-0043), or a manifest of the source compared with one of the
   target, made by the same recipe as (b).
3. For "the system works" in T-diff: a set of its own (`graphical.target`, an empty `systemctl --failed`, the user
   logs in, the network is up), or the check the VM tests have, with the full set left to M15.

## Decision Outcome

Proposed by the assistant and accepted by the user (2026-11-29, "1 2 3 все да"):

- **Q29 is closed with (b), for `home` only.** The recipe is standard tools only: `find -printf` (type, mode, owner,
  group, path), `sha256sum` of every regular file, `getfattr -h -d -m - -e hex` of every entry (the ACLs and the
  SELinux labels included, which mtree would not see), each sorted with `LC_ALL=C`, and `diff`; an empty `diff` is
  a `home` restored bit for bit, shown without the code of smartsnap. `var`, `/etc`, the image and the Flatpaks are
  merges by design (7.5, 7.6) and are not in it. The manifest is made at every savepoint and by a command of the
  README, and lies on the disk beside its snapshot. Hard links are not told from copies (the content and the
  attributes are compared all the same).
- **T-diff compares manifests made by the same recipe**, not rsync against a copy (amends ADR-0043): one of the source
  before the last `send`, one of the target after the restore, over `home`, `var` and `/etc`. The recipe of the
  person is so run in the VM. A manifest says that an entry differs, not how; the cached source VM can be booted to
  look.
- **"The system works" in T-diff is the check the VM tests have:** the failed units are those of a fresh system. The
  full set of checks of the boot and of the work is M15's (10.7 step 2), decided once there.

### Consequences

- Good: kilobytes written instead of gigabytes; one recipe, tested by the VM; no second decision of the checks.
- Bad: the person's check covers `home` only; a snapshot that is not a savepoint has a manifest only when the person
  made one; `diff` of a manifest shows what differs, not the bytes.

### Confirmation

Pending: 10.5 steps 5 and 6 (T-diff, the recipe in E.22).

## Prior art

- **AIDE, Tripwire**: a database of path, attributes and digests taken before, compared after; the database is kept
  apart from what it checks (record, ADR-0043). Taken: the manifest and the comparison by attribute.
- **mtree(5)**: the same idea as a file format; no keyword for xattrs (ADR-0043), and not on the image. Not taken.
- **`sha256sum -c`** of GNU coreutils: a list of digests checked by the standard tool (from knowledge). Taken: the
  digests are the output of `sha256sum` itself.

## More Information

ADR-0042, ADR-0043, ADR-0057, Q29, E.19, E.20, E.22, 10.5, 10.7.
