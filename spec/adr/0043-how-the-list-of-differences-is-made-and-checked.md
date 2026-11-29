---
id: ADR-0043
type: decision
status: accepted
decision-makers: [user]
tags: [restore, testing]
amended_by: [ADR-0057, ADR-0088]
---

# ADR-0043: How the list of differences is made and checked

## Context and Problem Statement

ADR-0042 asks for one list of differences and an independent check of it. The user asked (2026-11-27) for the
practices of the field first. What was found, and what the assistant took from it; the user accepted it
(2026-11-27) with three additions, written into the points below.

## Decision Outcome

Accepted with three additions ("Принять запись с тремя дополнениями", "в) согласен", "да"): the two installs differ
in hardware and image, the comparison is `rsync -HAX` because mtree does not see xattrs, and "the system works" is a
set of checks named in E.20.

- **The rows are found by observation, not written from memory.** There is no exhaustive list of what makes an
  installation unique (the Preservation project of NixOS says so of its own list); file integrity tools advise to
  watch everything and exclude from what is observed, with a reason per exclusion (AIDE). Here: two fresh installs
  compared in the VM bound the rows of the program; the operations of `virt-sysprep`, which makes a system ready for
  cloning, are the list to check against (it names the ssh host keys, DHCP leases, persistent network names, which
  7.6 did not). The two installs are made different where a VM can be: another disk serial, another model of network
  card and MAC, the next version of the image. Two identical VMs cannot show what depends on the hardware or the
  image, since they share both. Only what a VM cannot imitate (real firmware, TPM, GPU; an image not yet released)
  gets a row from documentation or reasoning, and its reason says that it was not observed.
- **Narrow rows, by attribute.** A broad rule hides more than it meant to (the AIDE manual's example of rotated logs);
  a row names the attributes it concerns.
- **A list is never rewritten from an observed difference.** An automatically accepted baseline records whatever
  happened last (AIDE practice). A test fails on an unexplained difference; a person changes a list with a reason.
- **The check shares no code with the list.** Differential testing misses a fault both sides share; the comparison is
  done by a standard tool, `rsync -n -a -HAX --checksum --itemize-changes` run as root, against a copy of the source
  kept apart from the backup, after a real restore into an isolated system (the VM). Not mtree: the keywords of
  `mtree(5)` (libarchive 3.8.9, checked 2026-11-27) have none for extended attributes, so it would not see a wrong
  SELinux label; `rsync -X` does (a difference of one xattr shows as `.f........x`), and as root it compares every
  namespace except `system.*`, whose ACLs `-A` covers. mtree stays for the recipe of the person (Q29), which says that
  it does not check the labels. The check also asks that the system works, not only that the bytes match (the practice
  of backup verification), by a set of checks named in E.20 before T-diff is written (as proposed: the boot reaches
  `graphical.target`, `systemctl --failed` is empty, the user logs in, the network is up).
- **Noise is its own list**, short, with reasons, checked by a fresh system booted twice.

### Confirmation

Pending: 10.5 steps 2 and 5.

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: core; how: prior art.
- `rsync -HAX` for the comparison, mtree rejected (named in this record); the rows by observation.

## More Information

Sources read on 2026-11-27: the AIDE manual and Red Hat's chapter on AIDE; nix-community impermanence and its
successor Preservation; the manual page of `virt-sysprep`; `machine-id(5)` and `systemd-firstboot(1)`; the literature
on the test oracle problem and differential testing; vendor guidance on verifying backups. ADR-0042, 10.5.
