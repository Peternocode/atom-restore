---
id: ADR-0055
type: decision
status: accepted
decision-makers: [user]
tags: [meta, spec]
amends: ADR-0001
amended_by: ADR-0077
---

# ADR-0055: An accepted record stays as it was accepted; git is the seal

## Context and Problem Statement

ADR-0001 says that in an accepted record only the status fields change, and nothing checked it: the guard compared
the links of the records, not their text. In two days the assistant changed accepted records beyond that: the
Confirmation of ADR-0037 (allowed only by ADR-0002, which is `proposed`) and a sentence of the Context of ADR-0040 at
its acceptance. The user asked how immutable records can be changed and whether they can be made immutable for real.
The danger is a mistake of the assistant, not an intent; protection that needs the user at every acceptance
(`chattr +i`, a signed seal) is not taken while the repository has one user and no remote (Q27).

## Considered Options

1. Move the status, the links and the Confirmation into the index, and seal the whole file.
2. Keep the format; seal the part that may not change, against the first commit where the record was accepted
   (chosen).
3. A rule of Claude Code that refuses writes to `spec/adr/`.
4. `chattr +i`, or a seal signed by the user.

## Decision Outcome

Option 2 ("да, делай пункт 1"). After acceptance a record may change only its `status`, `superseded_by`,
`amended_by`, `revisit-when` and its section Confirmation (how a decision is checked can change while the decision
stays); anything else is amended by a new record. A test compares that fixed part with the record in the first commit
where its status was `accepted`; git is the seal, so there is no file of seals to edit by mistake. A correction of
the fixed part (a typo) is a row of `decisions.CORRECTIONS` with the user's word for it.

### Confirmation

`tests/test_decisions.py::AcceptedRecordsStayAsAccepted`.

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: generic; how: prior art.
- MADR's immutable accepted records, amended by a new one (to check); git as the seal: own.

## More Information

ADR-0001, ADR-0002 (its rule on the Confirmation is taken here by the user); ADR-0054, the first amendment made this
way.
