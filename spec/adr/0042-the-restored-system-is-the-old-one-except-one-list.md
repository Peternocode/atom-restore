---
id: ADR-0042
type: decision
status: accepted
decision-makers: [user]
tags: [restore, scope, vision]
amended_by: [ADR-0057, ADR-0066]
---

# ADR-0042: The restored system is the old one, except one list of differences

## Context and Problem Statement

D3 restores a system from lists and recipes onto a fresh installation, and where both systems have something the fresh
one wins: `/etc` without the never-transferred groups and with "keep the new file" for files both have (7.6), `var`
as the fresh one with the directories of a table (7.5), the accounts not at all. The user expected (2026-11-27) that
the restored system would differ "only by what `config.toml` sets", found that it differs by lists that are not
named anywhere the person looks ("умалчиваем или составляем списки исключений которые непонятно где лежат и по
какой логике проверяются"), and that the accounts are part of the person's identity on the machine and cannot be
made again.

## Considered Options

1. (A) The old system except one list of differences, each with its reason, shown by name.
2. (B) D3 as it is, with every difference named in the plan and the lists in one place.

## Decision Outcome

Option A ("A, M12 ждёт этого решения"), with the form the user asked for: **one machine-readable list** (JSON), used
when the backup is written, to show how the future restored system will differ from this one, and when it is
restored, to show what may differ from the fresh system it is restored onto; and an **independent check** that the
list matches what really differs, not a second computation of the list ("можно только повторить операцию
составления этого json с теми же ошибками?"). M13, 10.5. It replaces D3 for `/etc`, `var` and the accounts; the
image and the Flatpak lists stay as D3 says.

### Confirmation

Pending: T-diff (10.5 step 5).

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: core; how: prior art.
- Time Machine writes the exclusions of each backup into it, `.exclusions.plist` with `standardExclusionPaths`,
  since Big Sur in place of `StdExclusions.plist` (searched); taken: the list in every backup; not: a list of paths
  only, without reasons.

## More Information

D3, 7.5, 7.6, Q13; ADR-0043 (how the list is made and checked); M12 waits for M13.
