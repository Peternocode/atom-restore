---
id: ADR-0001
type: decision
status: accepted
decision-makers: [user]
tags: [meta, spec, git]
amended_by: [ADR-0002, ADR-0044, ADR-0055, ADR-0113]
---

# ADR-0001: A decision log of MADR records beside the spec

## Context and Problem Statement

The spec (`spec/`) is the one source of what is true now, and it is edited in place: once a rule is rewritten, why it
was chosen, what was rejected and who chose it are only in git history or gone. A review of the project's discipline
(2026-11-26) found choices of the assistant standing in the spec as if decided (E.15: "Not Hypothesis: it would be a
dependency of the tests themselves"), which the user then called a strange pattern. Appendix B, a table of earlier
and current positions, holds a reason in one cell and has no status, no supersession and no author.

## Considered Options

1. Keep the spec alone, with Appendix B.
2. Decisions in commit trailers only.
3. One file per decision beside the spec, linked to git (chosen).

## Decision Outcome

Chosen option 3, in the form of record 0009 of the user's `claude-skills` repository (MADR 4.0, foxhole's
`docs/adr/`), with what other ADR tools compared on 2026-11-26 have and that form lacks (10.2, item A):

- **The spec says what is true; a record says why.** The spec stays the one source of the current rule and names
  its record by number (`ADR-0012`) where that helps; a record holds the context, the options, who decided, what was
  rejected and what it replaces. A record never restates the current rule in a way that must be kept in step.
- **Files:** `spec/adr/NNNN-slug.md`, numbered in sequence, never renumbered; `spec/DECISIONS.md` is the index.
- **Front matter:** `id`, `type` (`decision` | `finding` | `fix`), `status` (`proposed` | `accepted` | `rejected` |
  `deprecated` | `superseded`), `decision-makers`, `tags`; optional `superseded_by`, `supersedes`, `amends`,
  `amended_by`, and `revisit-when`. No date field: the date is `git log --diff-filter=A --format=%ad -- <file>`.
- **Who decides.** `accepted` and `rejected` only on the user's word, with `user` in `decision-makers`. A choice
  the assistant makes while working and the user has not answered is written `proposed` (rule in CLAUDE.md).
- **Revisit when.** A `proposed` record, and one tagged `deferred`, says in `revisit-when` what would make it worth
  deciding: a decision put off without a condition is never taken up again.
- **Confirmation** (MADR 4.0): an accepted decision ends with a `### Confirmation` section that names the tests
  that hold it (`tests/test_x.py::Class.test_name`); the guard checks that they exist, so a decision held by no
  check shows.
- **An accepted body is not edited for meaning.** A later record supersedes or amends it; in the old one only the
  status fields change. Links are written on both sides (`supersedes` / `superseded_by`, `amends` / `amended_by`).
- **Link to git:** a commit that records or carries out a decision ends with `Decision: ADR-NNNN`, next to
  `Spec:` and `Co-Authored-By`. References go from commits to records, never from records to commit hashes.
- **Minimum first.** Appendix B stays as the history before the log, with a pointer here; D1–D9 and the decided
  questions of section 11 stay where they are and are not copied into records.

### Consequences

- Good: a fresh session finds why a rule is as it is, and whether the user decided it, by reading files; a decision
  that nothing checks shows in the report.
- Bad: one more place to keep; the guard makes a mismatch between the records, the index and the history a failing
  test, but it cannot tell for certain whether a commit should have had a record, so it warns when a change of a
  decision of the spec comes without `Decision:` (AdrPlus asks an agent the same question before a commit; here a
  pattern does).

### Why the other options were rejected

- 1: it is what let an assistant's choice pass for a decision.
- 2: a trailer has no status and cannot be superseded later; a fresh session reads files, not the history.
- Not taken from the tools compared: `consulted` and `informed` (one person decides), a static site of the log, a
  CLI that creates records.

### Confirmation

How the guard is built is ADR-0002. `tests/test_decisions.py::DecisionLog` checks the numbering, the front matter, `revisit-when`, every `ADR-NNNN`
reference in the records, the spec and CLAUDE.md, the links both ways, the Confirmation of accepted decisions, the
index, and every `Decision:` trailer in the history; `tests/test_decisions.py::Helpers` checks its pieces and the
warning of the hook. `tools/decisions.py report` lists the `proposed` records with how long since each was touched
(as `report-open-questions.ts` of foxhole) and the accepted decisions that no test holds yet.

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: generic; how: prior art.
- MADR 4.0 (named in this record).

## More Information

MADR: adr.github.io/madr. Record 0009 of `claude-skills`: `docs/adr/0009-decision-records-madr-with-git-trailers.md`
in that repository. A practice document shared by the user's projects is an idea of that repository (its I6), not
decided here.
