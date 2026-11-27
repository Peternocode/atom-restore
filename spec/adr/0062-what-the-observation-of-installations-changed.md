---
id: ADR-0062
type: decision
status: proposed
decision-makers: []
tags: [restore, testing]
revisit-when: the user reads the choices below, or step 3 of M13 starts
---

# ADR-0062: What the observation of installations changed

## Context and Problem Statement

Step 2 of M13 observed three installations (E.20): the noise of a reboot, what makes an installation unique, and
what another image changes. The assistant turned what it found into rules of E.23 and into one change of the plan of
step 3, while working unattended; the user has not answered.

## Decision Outcome

- **Six rules added to E.23.** Always: the record of the installation (`log/anaconda`, `roothome/anaconda-ks.cfg`),
  the home of the login screen (`lib/plasmalogin`), the network leases. On the same machine they do not hold
  (`unless: same machine`, ADR-0061): the ssh host keys, the identity of the network (`lib/NetworkManager/secret_key`),
  the drift of the clock (`lib/chrony/drift`). Until step 3 the restore applies only the rules that hold always:
  `restore_etc.never_group` and `differences.VAR_NEVER` leave out a rule with `unless`, so a fresh restore behaves as
  before for the ssh host keys; the three new rules of `var` that hold always are now refused by `--var-take`.
- **Not made rules:** `cups/subscriptions.conf` (7.6 already keeps the fresh one: it is in the fresh diff and differs;
  a rule would change the counts that T-etc-fresh measured), `localtime` (the person's choice in the installer), the
  journal, `tuned-ppd.log` and a lock file of `cups` (noise, step 5).
- **Step 3 restores `/etc` by the `config-diff` of the backup**, not "every entry of the backup except the rows". The
  fresh `/etc` of an ostree system is the image's defaults plus what the installer wrote; between the images of
  2026-10 and 2026-11, 256 files of `/etc` outside the rules differ only because the image changed. Taking every entry
  of the old `/etc` would put the old image's defaults over the new one's; taking the entries marked `A` or `M` is
  what ostree itself does at an update, and it keeps the meaning of ADR-0042 (the old system, except the list), since
  an unchanged default is no decision of the person.

### Confirmation

`tests/test_differences.py` for the rules; step 3 of M13 for the restore of `/etc`.

## More Information

ADR-0042, ADR-0043, ADR-0057, ADR-0061, E.20, E.23, 10.5.
