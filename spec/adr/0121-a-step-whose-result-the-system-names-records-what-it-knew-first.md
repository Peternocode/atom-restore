---
id: ADR-0121
type: decision
status: accepted
decision-makers: [user]
tags: [restore, resume, tests]
amended_by: ADR-0122
revisit-when: the mark in the origin file is checked on the host (it may replace the list); or a second step is found whose result the system names
---

# ADR-0121: A step whose result the system names records what it knew before the command, and finds its result in the world

## Context and Problem Statement

The exhaustive sweep of ADR-0120 (2026-12-12) found that a crash after `ostree admin deploy` of A0 and before
`wayback.step` writes `state[KEY]["copy"]` leaves two copies on the rerun: `made()` looks for the copy by the record,
finds none, and deploys again; the first copy stays in the boot menu, unpinned, and nothing removes it or says so.
The check of the sweep (the tree and the removals) does not see it; a wrong `pin` of the double hid it for a while.

Why the design allowed it (the user asked, 2026-12-12):
- the state file and the system are two records of one fact, written one after the other; the window between them is
  in every step, and the rule that closes it ("recorded before anything moves", `progress.exchange_step`, E.21 B5) is
  a habit of single steps, not a rule of the frame `run_phase`;
- `verify` of A0 consults the record, not the world, so a lost record means "not made";
- A0 is the one step whose result is named by the system (the number and the identifier of the deployment come after
  `deploy`), so the name cannot be written down first as `home.restored` and the stamp of `etc` are;
- the sweep compares files; deployments, pins and packages are outside its comparison.

## Decision Outcome

Decided by the user on 2026-12-12: the list of deployments now, the mark in the origin file after it is checked on
the host ("да"). The wording is the assistant's.

1. **The rule of the frame.** A step whose result is named by the system (today: A0) writes into `state.json`, before
   the command, what it knew (for A0: the identifiers of the deployments, with the commit and the `osname` it is about
   to copy). Its `verify` and its rerun look for the result **in the system** by that record: a deployment that is not
   in the list and has the same commit and `osname`. Found: it is adopted (recorded, and pinned if it is not). Not
   found: it is made. The record is a hint; the system decides.
2. **A0 first.** `wayback.step` follows the rule; nothing else in the restore needs it today (the other steps
   name their results themselves: B5 and B7 by `<name>.restored`, the stamps of `etc`, the exchange by ids read
   before it moves).
3. **The sweep compares the whole double, not only the tree** (an addition to invariant 4 of ADR-0120): after the
   rerun the objects that no file shows (the deployments and their pins, the staged deployment, the kernel
   arguments, the packages, the Flatpaks) equal those of the uninterrupted run; a crash leaves nothing more in them.
4. **Orphans are said.** The report of C5 and `--abandon` (ADR-0119) say when the list of deployments holds a copy of
   the commit that the restore did not record and that is not pinned; they do not remove it.

### Consequences

- Good: the window between the command and the record stops being a place where a copy is lost; the sweep checks
  the class, not the one case.
- Bad: one more thing recorded before a command; the search "same commit and `osname`, not in the list" is a guess, and
  an update that adds a deployment of the same commit at the same time would be taken for ours (A0 waits for the
  lock of the system first, `wait_idle`, so the window is closed only as far as that wait holds).

### Confirmation

`tests/prop/test_restore_rerun.py` (the whole state of the double, `outside_the_tree`, after a crash at each of the 27
changes, before and after) and `tests/test_wayback.py` (the intent before the command; a copy not recorded is adopted).
Done for A0 on 2026-12-12; the report of C6 (not C5: it is where the copy is named) and `--abandon` name a copy that is not recorded (item 4, `tests/test_wayback.py::WayBackTests`, done 2026-12-12).

## What it assumes of the system

- That `rpm-ostree status --json` shows a deployment made by `ostree admin deploy` with its identifier, commit and
  `osname` at once: the double and the recording in E.21 say so; read, not run again.
- That a deployment made and not pinned stays in the boot menu (`--retain`): from E.21 and the host's record; this
  session reproduced it on the double only, not on a system.
- Not checked: that `ostree` keeps an extra group written into the origin file passed by `--origin-file`. If it does,
  the group with the identifier of the run is a mark of ours in the system, the analogue of a client token, and
  replaces the search by commit; to be checked on the host or in the VM before it is relied on.
- What else acts on the same resource: an update of the system (`rpm-ostree`, `bootc`) adds deployments; `wait_idle`.

## Prior art

- Why: supporting; how: prior art.
- **Terraform**: a resource created, the process killed before the state is written, is a "zombie resource"
  ([Encore](https://encore.dev/articles/terraform-resource-already-exists),
  [HashiCorp forum](https://discuss.hashicorp.com/t/created-resources-not-saved-in-the-state-how-to-recover/63418),
  [lifecycle](https://developer.hashicorp.com/terraform/internals/v1.1.x/lifecycle)); the cure is by hand
  (`import`). Taken: the finding that the record can lose a thing the system has. Not taken: leaving it to the person.
- **Idempotency tokens of cloud APIs** (EC2 `ClientToken`): the client picks a token that identifies the request, a
  retry gets the same resource. Taken: the idea of a mark chosen by the client (the group in the origin file, if it is
  kept). Not taken yet: not checked on ostree.
- **Write-ahead logging, sagas** ([Wikipedia](https://en.wikipedia.org/wiki/Write-ahead_logging),
  [agents](https://tianpan.co/blog/2026/04/12/write-ahead-logging-for-ai-agents-crash-safe-execution)): the intent is
  recorded before the effect; after a crash a pending entry means "ask the system if it happened"; the local record
  is a hint. Taken: both.
- From the assistant's memory, not searched: Kubernetes controllers list objects by label and owner reference and
  adopt what they find; Ansible keeps no record and looks at the system each time.

## More Information

ADR-0014, ADR-0113, ADR-0118, ADR-0119, ADR-0120; 7.2, E.21 (A0, B5); `src/smartsnap/wayback.py`,
`src/smartsnap/progress.py`; `tests/prop/test_restore_rerun.py`.
