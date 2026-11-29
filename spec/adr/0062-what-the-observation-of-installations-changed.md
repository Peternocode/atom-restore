---
id: ADR-0062
type: decision
status: accepted
decision-makers: [user]
tags: [restore, testing]
revisit-when: step 3 of M13 starts
amended_by: [ADR-0065]
---

# ADR-0062: What the observation of installations changed

## Context and Problem Statement

Step 2 of M13 observed three installations (E.20): the noise of a reboot, what makes an installation unique, and
what another image changes. The assistant turned what it found into rules of E.23 and into one change of the plan of
step 3, while working unattended; the user accepted it on 2026-11-28, after the amendments below (the
subscriptions of `cups`, the entries `D`).

## Decision Outcome

- **Six rules added to E.23.** Always: the record of the installation (`log/anaconda`, `roothome/anaconda-ks.cfg`),
  the home of the login screen (`lib/plasmalogin`), the network leases. On the same machine they do not hold
  (`unless: same machine`, ADR-0061): the ssh host keys, the identity of the network (`lib/NetworkManager/secret_key`),
  the drift of the clock (`lib/chrony/drift`). Until step 3 the restore applies only the rules that hold always:
  `restore_etc.never_group` and `differences.VAR_NEVER` leave out a rule with `unless`, so a fresh restore behaves as
  before for the ssh host keys; the three new rules of `var` that hold always are now refused by `--var-take`.
- **Not made rules:** `localtime` (the person's choice in the installer), the journal, `tuned-ppd.log` and a lock
  file of `cups` (noise, step 5). `cups/subscriptions.conf` is not a rule yet: today 7.6 keeps the fresh one (it is in
  the fresh diff and differs), and a rule now would change the counts that T-etc-fresh measured. It becomes a row of
  E.23 in step 3, since the restore of model A has no "changed on both, the fresh one is kept" and would take the old
  file (found by the inventory of step 3, 2026-11-28).
- **The entries `D`** stay "listed, not acted on" (7.6) until step 3 decides them. The experiment of 2026-11-28 (E.20,
  "The deletions of defaults") showed that a deletion of a default lasts reboots and a new deployment unless tmpfiles
  names the file, and that deleting `nsswitch.conf` breaks the system; so carrying out a `D` of the backup can break
  the restored system, and its copy beside it (D7) helps only while the system still boots. Proposed for step 3: a
  `D` is shown and not carried out by default; carrying it out is the person's choice per entry.
- **Step 3 restores `/etc` by the `config-diff` of the backup**, not "every entry of the backup except the rows". The
  fresh `/etc` of an ostree system is the image's defaults plus what the installer wrote; between the images of
  2026-10 and 2026-11, 256 files of `/etc` outside the rules differ only because the image changed. Taking every entry
  of the old `/etc` would put the old image's defaults over the new one's; taking the entries marked `A` or `M` is
  what ostree itself does at an update, and it keeps the meaning of ADR-0042 (the old system, except the list), since
  an unchanged default is no decision of the person.

### Confirmation

`tests/test_differences.py` for the rules; step 3 of M13 for the restore of `/etc`.

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: core; how: own (needs its own).
- Observed (E.20).

## More Information

ADR-0042, ADR-0043, ADR-0057, ADR-0061, E.20, E.23, 10.5.
