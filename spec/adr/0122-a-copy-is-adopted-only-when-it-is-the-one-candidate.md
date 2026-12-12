---
id: ADR-0122
type: decision
status: accepted
decision-makers: [user]
tags: [restore, resume]
amends: ADR-0121
revisit-when: the mark in the origin file is checked on the host; or a run stops on two candidates in practice
---

# ADR-0122: A copy found after a crash is adopted only when it is the one candidate

## Context and Problem Statement

ADR-0121 item 1 adopts "a deployment that is not in the list and has the same commit and `osname`". The check of
practices (2026-12-12) found that the tools that must find what a crashed run made, where the service names the
result, adopt it only after proving the owner and the parameters, and keep and report what they cannot prove
(Cluster API AWS, Azure, one blog; see Prior art). One candidate by commit and `osname` is not proof of the owner
when two exist: a copy of an earlier stopped run, or a deployment an update made.

## Decision Outcome

Decided by the user on 2026-12-12 ("да"). Item 1 of ADR-0121 reads, from now:

- **Exactly one** candidate (not in the list recorded before the command, the same commit and `osname`): adopted,
  recorded, and pinned if it is not.
- **None**: the copy is made.
- **Two or more**: nothing is made and nothing is guessed; the run stops with exit 3 and names them; the person says
  which is ours or removes one.
- The sweep of ADR-0120 has this case: before the crash the system already holds an unrecorded copy of the commit;
  the run stops, and no third copy is made.

### Consequences

- Good: no guess about the owner; the person is told, not surprised by a copy kept or lost.
- Bad: a stop in a rare case; the person must read the names.

### Confirmation

`tests/test_wayback.py::WayBackTests`, the test of two candidates (done 2026-12-12). The case is a test of
A0, not a point of the sweep: the sweep's runs know of no second deployment.

## What it assumes of the system

- That the list of deployments before the command is complete: `rpm-ostree status --json`, as ADR-0121.
- Not checked: that an update running in the same minute cannot add a candidate; `wait_idle` closes it as far as it
  holds (ADR-0112).

## Prior art

- Why: supporting; how: prior art.
- Checked 2026-12-12: [Cluster API AWS](https://go-mod-viewer.appspot.com/sigs.k8s.io/cluster-api-provider-aws@v1.5.5/docs/proposal/20181010-aws-resource-handling.md),
  [Azure Verified Modules](https://azure.github.io/Azure-Verified-Modules//spec/BCPNFR24),
  [a blog on idempotent infrastructure](https://oneuptime.com/blog/post/2026-08-05-idempotent-infrastructure-partial-failure/view)
  (the only source of the advice to keep and report an orphan whose owner is not proved): look up by tag or attribute,
  verify the owner and the parameters before adopting; "create, then tag" is the weak point; a check "exists" alone
  races. Taken: one is adopted, several stop the run. Not taken: removing an orphan.
- [CrashMonkey and ACE](https://www.microsoft.com/en-us/research/publication/crashmonkey-and-ace-systematically-testing-file-system-crash-consistency/):
  crash at each point of a bounded set, the recovered state checked each time (the sweep of ADR-0120). Not read: how
  the expected state is made (ACM TOS 2019).
- Not found: whether `ostree admin deploy --origin-file` keeps an extra group of the origin file (the mark of ADR-0121).

## More Information

ADR-0113, ADR-0112, ADR-0120, ADR-0121.
