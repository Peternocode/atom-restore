---
id: ADR-0043
type: decision
status: proposed
decision-makers: []
tags: [restore, testing]
revisit-when: the user reads the practices below, or step 2 or 5 of M13 starts
---

# ADR-0043: How the list of differences is made and checked

## Context and Problem Statement

ADR-0042 asks for one list of differences and an independent check of it. The user asked (2026-11-27) for the
practices of the field first. What was found, and what the assistant takes from it; the user has not answered.

## Decision Outcome

- **The rows are found by observation, not written from memory.** There is no exhaustive list of what makes an
  installation unique (the Preservation project of NixOS says so of its own list); file integrity tools advise to
  watch everything and exclude from what is observed, with a reason per exclusion (AIDE). Here: two fresh installs
  compared in the VM bound the rows of the program; the operations of `virt-sysprep`, which makes a system ready for
  cloning, are the list to check against (it names the ssh host keys, DHCP leases, persistent network names, which
  7.6 did not).
- **Narrow rows, by attribute.** A broad rule hides more than it meant to (the AIDE manual's example of rotated logs);
  a row names the attributes it concerns.
- **A list is never rewritten from an observed difference.** An automatically accepted baseline records whatever
  happened last (AIDE practice). A test fails on an unexplained difference; a person changes a list with a reason.
- **The check shares no code with the list.** Differential testing misses a fault both sides share; the comparison is
  done by standard tools (`rsync --itemize-changes`, `bsdtar --format=mtree`), against a manifest kept apart from the
  backup, after a real restore into an isolated system (the VM), and checks that the system works, not only that the
  bytes match (the practice of backup verification).
- **Noise is its own list**, short, with reasons, checked by a fresh system booted twice.

### Confirmation

Pending: 10.5 steps 2 and 5.

## More Information

Sources read on 2026-11-27: the AIDE manual and Red Hat's chapter on AIDE; nix-community impermanence and its
successor Preservation; the manual page of `virt-sysprep`; `machine-id(5)` and `systemd-firstboot(1)`; the literature
on the test oracle problem and differential testing; vendor guidance on verifying backups. ADR-0042, 10.5.
