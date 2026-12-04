---
id: ADR-0099
type: experiment
status: accepted
decision-makers: [user]
tags: [spec, experiment, planning]
revisit-when: after 10 sessions that continue work from the plan
---

# ADR-0099: Experiment, the order of work derived from links in the plan

## Context and Problem Statement

The plan has no explicit order of what is next: it is read out of long statuses and notes such as "before M12", and
each continuation is a small investigation. A queue written by hand would be one more thing that goes stale (10.1 did).
The user (2026-12-05): an order built from exact links in the plan itself, changed by editing the plan; "it may be a
tree where one branch limits the growth of others"; an experiment with a way back to the old tracking.

## Hypothesis

An order derived from typed links in `spec/10-plan.md` makes a continuation cheaper and its choice of the next step
more reliable than reading the statuses, at an upkeep that does not outweigh it.

## Change

Started 2026-12-05 (the user). `tools/plan.py`, `tests/test_plan.py`, 10.1. For the open items only:

- a stable label on each (`M12`, `M11.2`), never a line number or a quote;
- on each, always, one or more of: `after: <label>` or `after: none`; `waits: user` or `waits: <event>`;
  `limited-by:` with four fields: what it refers to, what may be done now, what may not, and the sign that lifts it;
- these replace the phrases of order in the text, they do not repeat them;
- a script sorts them (`graphlib`) and the hook `SessionStart` shows what is ready, limited and blocked;
- a test fails on: a link to a label that does not exist, a cycle, an open item without a link, a `limited-by`
  with an empty field or pointing at a closed item.

What no check catches: a dependency forgotten or wrong, a status not updated, a limit overstepped, order written in
unfamiliar words. These rest on discipline.

## Metric

For a session that continues work from the plan: what is read before the first change (`tools/nav.py`); whether the
user had to correct the choice of the next step. For upkeep: how often the check failed for a form error, how often a
link turned out missing or wrong, and the user's judgement of whether the output of the hook helps.

## Baseline

Taken 2026-12-05, before the change (`tools/nav.py report`): in the 10 sessions that read the spec before their
first change, the characters read before it were 3 426, 11 638, 60 390, 75 704, 101 537, 105 852, 116 461, 124 772,
130 006 and 134 200 (median about 104 000). The sessions are not separated into those that continued work from the
plan and the others, and the transcripts report does not give the corrections of the next step: for that the
comparison is the user's judgement.

## Way back

Kept only if it is better in something and worse in nothing the user cares about. Otherwise it is rolled back: the
change is made in commits of its own, apart from other work, so that the links, the script, the test and the hook are
reverted, and the phrases of order they replaced return to the plan. Milestones added meanwhile get those phrases by
hand.

## Prior art

Searched 2026-12-05; mostly secondary sources (blogs, overviews).

- **A queue from dependencies**: `bd ready` of [beads](https://github.com/steveyegge/beads), `depends` of
  Taskwarrior. Taken: the order is computed, not written.
- **A link to a fragment**: stable identifiers (StrictDoc, Sphinx-Needs); Doorstop keeps a fingerprint of the linked
  text and marks the link suspect when it changes
  ([validation](https://doorstop.readthedocs.io/en/v2.0/cli/validation/)). Taken: labels. Not: the fingerprint,
  which asks for a confirmation at every edit.
- **A limit, not an order**: the four scheduling links say when to start or finish only
  ([dependency](https://en.wikipedia.org/wiki/Dependency_(project_management))). A conditional go of Stage-Gate
  records the open condition, with a limit
  ([decisions](https://umbrex.com/resources/rd-playbooks/the-product-development-roadmap-playbook/making-stage-gate-and-portfolio-funding-decisions/)).
  Taken: the condition written out with its limit and the sign that lifts it. Not: owners and deadlines.
- **Stages with criteria**: Kubernetes KEPs scope work out of alpha
  ([KEP-2837](https://github.com/kubernetes/enhancements/blob/master/keps/sig-node/2837-pod-level-resource-spec/README.md)).
  Supporting only.
- **Drum-Buffer-Rope**: the constraint sets the pace of what is before it. Not taken: about flow, not a link.
- A ready machine-readable "limits the growth of" link was not found.

## More Information

10; ADR-0044 (experiments).
