---
id: ADR-0072
type: decision
status: accepted
decision-makers: [user]
tags: [restore, cli]
revisit-when: a person is asked the item and does not know what to answer
---

# ADR-0072: The wording of the item of the identity, checked against its prior art

## Context and Problem Statement

ADR-0061 asked that the item of the identity of the computer be checked against clig.dev and the installers before
it is final (step 4 of M13, part d). The item (`restore_var.Identity.lines`, 7.4) already had its default from
`same_machine`, the evidence, when to choose each answer, and the files it covers.

## Decision Outcome

Chosen by the assistant (AFK, 2026-11-29); accepted by the user on 2026-12-12 ("да"). The item stays one item of the template with the answers `backup` and
`new` and the flag `--identity`; two things change after the prior art:

- Each answer names the circumstance in the words of VMware's question, which asks the same: `backup` when the
  backed-up computer "moved here" (it is this one, or it is gone for good), `new` when "this is a copy" (that one is
  still in use).
- `new` is also the answer when the person is not sure: VMware's advice for its question, and the cheaper mistake
  here (a new identity costs the pairings and the trust of ssh clients; a doubled one confuses the network and ssh).
  The default stays the evidence of `same_machine`.

What clig.dev asks the item already does: a flag answers every prompt (`--identity`), nothing is asked without a
terminal and the run says which flag to pass (section 8), the default is the right thing for most (by the hardware),
and the plan of B6 then says what the answer changed.

### Confirmation

`tests/test_restore_system.py` (`IdentityTests`).

## Prior art

- VMware Workstation and Fusion, on a virtual machine that was moved or copied: "I moved it" keeps its UUID and MAC
  addresses, "I copied it" gives new ones; Broadcom's KB 1541 advises "I copied it" when you do not know. Taken: the
  circumstance as the question, and the safe answer when unsure.
- VirtualBox, cloning a machine: "Generate new MAC addresses for all network adapters" is the default, the right one
  when both machines run on one network. Taken: the reason given for `new`.
- macOS Migration Assistant carries the old computer's name over; a vendor of a backup agent notes that its unique
  id moves with it and two computers then share it. Taken: nothing beyond the warning that is already there.
- clig.dev, "Arguments and flags" and "Interactivity": never require a prompt, a flag for every input, no prompt
  without a TTY, "make the default the right thing for most users". Taken: checked, already so.

## More Information

ADR-0061, ADR-0064, ADR-0067, 7.4, section 8, 10.5 step 4.
