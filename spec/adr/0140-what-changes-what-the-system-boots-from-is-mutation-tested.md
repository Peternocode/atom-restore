---
id: ADR-0140
type: decision
status: accepted
decision-makers: [user]
tags: [testing, safety, restore]
revisit-when: a command that changes the deployments or the boot entries is added
---

# ADR-0140: The modules that change what the system boots from are mutation tested

## Context and Problem Statement

The modules of mutation testing follow from the owners of the deleting commands (ADR-0084). `wayback` and `restore_os`
delete nothing and were left out, though the way back and the boot of the restored system depend on them (the
architecture pass of 2026-12-13, finding 1).

## Considered Options

1. Add the two modules to `mutated_besides` with a reason.
2. A class of commands that change what the system boots from; its modules follow (chosen by the assistant).

## Decision Outcome

Option 2. `boot_commands` of `spec/data/policies.json` names the commands; a module that builds one is in
`[tool.mutmut]`, checked by `tests/test_measure.py`.

### Consequences

- Good: a new module that deploys or changes kernel arguments joins by itself.
- Bad: a longer mutation run; a command built another way than the words named is not seen.

### Confirmation

`tests/test_measure.py` (a module that builds a command of `boot_commands` is in `[tool.mutmut]`).

## What it assumes of the system

That these commands are the ones that change the deployments on Bazzite: from their manuals, **not checked** further.

## Prior art

The project's own classes of commands (ADR-0084, F2). Mutation tools select by path only (`only_mutate` of mutmut);
nothing was searched beyond that.
