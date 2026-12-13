---
id: ADR-0061
type: decision
status: accepted
decision-makers: [user]
tags: [restore, cli]
amended_by: ADR-0132
---

# ADR-0061: One definition of the same machine, and one question of the identity of the computer

## Context and Problem Statement

Step 2 of M13 left to the user what counts as the same machine, because on the same machine the identity of the
installation (`machine-id`, `hostname`, the ssh host keys) would be kept. A definition exists since the first draft:
`restore_var.same_machine` (E.21, 7.5), the DMI fields both systems know are equal and every Bluetooth adapter of the
backup is here; until now it decided only Bluetooth pairings, fingerprints and `boltd`. The assistant first proposed a
stricter one for the identity (`product_uuid` required), then judged a mistake in either direction mild: a clone
matters only when both computers run at once, usually on one network (a DHCP lease, journals of the same name, ssh
clients that cannot tell them apart), and the other way only splits the journal and makes ssh clients warn. The user
asked on what grounds a person would choose in the template of section 8: a line per file (`machine-id: keep`) gives
none.

## Considered Options

1. A stricter definition for the identity: `product_uuid` must match.
2. One definition for everything, and a line of the template per file.
3. One definition for everything, and the identity as one item of the template, in the person's terms (chosen).

## Decision Outcome

Option 3 ("да, записывай и коммить"):

- The same machine is `same_machine` for every rule with `unless: same machine`; there is no second definition.
- The identity of the computer is one item of the template of `restore system`, not a line per file. Its default
  comes from `same_machine` (keep the backup's on the same computer, a new one otherwise); it shows what the default
  rests on (the DMI fields and the Bluetooth adapters that matched, or that there were few); and it says when to
  choose the other (keep: this is the same computer, or the one the backup came from is gone for good; new: that
  computer is still in use). The files behind it are shown in the detailed output. The wording is checked against
  clig.dev and the installers before it is written (as for every question of section 8).
- The program knows the evidence, the person knows the circumstance (whether the old computer still runs); the item
  asks for the circumstance.

### Confirmation

Pending: steps 3 and 4 of M13 (`spec/changes/m13-list-of-differences/tasks.md`).

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: core; how: prior art.
- VMware's "I moved it" (the UUID and the MAC kept) or "I copied it" (new ones) (searched); taken: one question
  decides the identity; not: asked without a default (here the default comes from `same_machine`).

## More Information

ADR-0042, ADR-0057, E.21, 7.5, section 8, 10.5.
