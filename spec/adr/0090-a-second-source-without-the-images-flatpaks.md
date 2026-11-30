---
id: ADR-0090
type: decision
status: accepted
decision-makers: [user]
tags: [development, vm]
amends: [ADR-0010]
---

# ADR-0090: A second cached source without the image's Flatpaks, for the scenarios that keep lib/flatpak

## Context and Problem Statement

Since M13, B7 receives the backup's `var` whole (7.5), so every restore scenario writes the 7.2 GB of the image's
system Flatpaks, whatever `--var-keep` then keeps: the saving of ADR-0010 is lost. Measured in step 7 of M13
(E.20, 2026-11-30): 63.5 GB a run of every VM test, against 37.6 GB after M10. Three scenarios, `test_full`,
`test_continue` and `test_other_machine`, restore with `--var-keep lib/flatpak`: what they check of Flatpak is C2,
which installs the backup's list (`flatpak-system.txt` of the bundle, not `var`) from the local remote. The
backup's `lib/flatpak` is received and then replaced by this system's.

## Decision Outcome

The user (2026-11-30), on the proposal and its risks: "да, оформи и сделай".

- A second cached source, `small`: the same as the first, and before the savepoint the system Flatpaks of the image
  are uninstalled but `org.smartsnap.Hello` and the runtime it needs (`flatpak uninstall --unused`). Its `var` is
  smaller by the applications and runtimes that the image brought.
- `test_full`, `test_continue` and `test_other_machine` restore from it. `test_restore` (the copy of `lib/flatpak` on
  the real directory, T-diff) and `test_resume` (a kill and a timing that depend on the size of what B7 receives;
  its wait outgrew 600 s in the same step 7) stay on the full source.
- Both are built by the same code under the same key (E.20, the cache of the source); the name of a cache entry
  carries its variant, and a miss of one removes only the entries of that variant (and of the format before it),
  never the other's.
- Every scenario that uses a source checks first that the source has what the scenario then checks
  (`scenario.missing`), so a check cannot pass because there is nothing left to check.

### Consequences

- About 21 GB less a run was expected; measured 17 GB (E.20, 2026-11-30: 46.4 GB a run on the cache instead of
  63.5 GB). A change of what the source depends on rebuilds both: 11.0 GB for the two with their source VMs, and
  about 10 minutes.
- The three scenarios restore a system without the image's Flatpaks in its backup: a fault that shows only with a
  large `var` is left to `test_restore` and `test_resume`.

### Confirmation

`tests/test_scenario.py` (the names of the variants, what a miss removes); the preconditions in the three scenarios;
the next run of the VM tests, with its writes (E.20).

## Prior art

- Test fixtures sized per test (a small fixture for logic, the large one where size matters), as in the data sets of
  benchmark and integration suites. Taken: the large source stays for the scenarios where size is the point.
- ADR-0010: the same aim, fewer copies of `lib/flatpak`, by `--var-keep`; amended, since `--var-keep` no longer
  saves the receive.
