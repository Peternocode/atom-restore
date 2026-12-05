---
id: ADR-0108
type: decision
status: accepted
decision-makers: [user]
tags: [restore, data-safety]
amends: []
---

# ADR-0108: The checks of a restored system, and the form of the way back

## Context and Problem Statement

Rules 1 to 3 of ADR-0106 need their form: what "the system works" means, and how the way back is kept and told.

## Considered Options

1. No checks of its own: the person looks.
2. Three checks: the graphical login is reached; no failed unit that the system did not have before the restore; the
   user's home is there and theirs (chosen).
3. Checks of the screen, sound and applications: they cannot be made from a command.

## Decision Outcome

Option 2: the set proposed by the assistant and accepted by the user ("подходит такой набор проверок, делай",
2026-12-05). The form, a choice of the assistant that the user has not seen:

- Step A0, module `wayback`: before the first write of the system, `ostree admin deploy --retain --not-as-default` of
  the booted commit with its origin, then `ostree admin pin` (ADR-0107). Asked with "Make the copy?"; declining stops
  the restore. It refuses while another deployment waits for the next boot. A restore begun without it gets none.
- Step C6, after phase C: the booted deployment against the one expected, the three checks, what is not checked, and
  how to go back (the pinned copy in the boot menu, then `mv -T --exchange` of `home` and `var`); the same in
  `outcome.json` of the progress directory. The checks report; nothing is undone by them.
- The copy stays pinned; the person unpins it.

### Consequences

- Good: a way back that does not depend on the automatic rollback.
- Bad: one more entry in the boot menu and its space in `/boot`; checks seen only when phase C runs, so a system
  that never reaches it is the person's to take back by the lines of A0.

### Confirmation

`tests/test_wayback.py`; the VM test of the restore.

## Prior art

- Why: core; how: prior art.
- Android A/B, snapper, NixOS: ADR-0104. `ostree admin pin`: the stock way to keep a deployment.

## More Information

ADR-0106, ADR-0107; 7.2.
