---
id: ADR-0031
type: finding
status: proposed
decision-makers: []
tags: [provenance, open-question, meta]
revisit-when: the user goes through the list below; each item answered becomes accepted (a record of its own, or the mark "user" in the spec) or is reopened
---

# ADR-0031: Decisions of the spec without the mark of the user

## Context and Problem Statement

Step 1 of M10 (10.2): before the log, the spec marked some decisions as the user's ("decided 2026-11-20, user") and
others only with a date. An unmarked one may be the user's, a choice of the assistant that the user saw and let
stand, or a choice nobody looked at again (as "Not Hypothesis" in E.15 was, ADR-0013). This record lists them for
the user to confirm or reject; it does not decide them.

How they were found: every sentence of the spec with "decided" and no "user" in it, and every stated rejection
("Not …", "rejected", "not kept"), on 2026-11-26. Not found by this: a choice written as a plain fact with neither
word. Decisions D1–D9, which are the user's by the summary of section 1, are not listed; Q13, Q17 and Q22 were
questions put to the user, and are listed only where the sentence does not say so.

## The list

Choices of how the program behaves:

1. 5.9: `savepoint remove` says when a disk is connected and gives `atom-restore send` to remove it there too ("decided
   in M3"); E.18: `remove` does not remove the copy on a connected disk itself ("Decided while writing it").
2. 5.3: whether btrbk's `send_compressed_data` replaces recompressing on the target, "decided after reading" btrbk.
3. E.4: the temporary stream file instead of a pipe was rejected (it doubles the space a receive needs); a command
   may name a resolver that runs before the preflight (decided 2026-11-24).
4. E.5: the pool is decided once (2026-11-21).
5. E.14: opening the disk in one place, and reading the marker in one place (2026-11-23, after the architecture
   review); how `disk adopt` and `disk remove` name a disk (2026-11-22).
6. E.17: `list` and `restore path` either on an open backup disk or on the local snapshots, never both.
7. 7.6: `config.toml` restored like any other file of `/etc`; Q13 option (c) (2026-11-15, the question was the
   user's, the default taken from the comparison is not marked).
8. E.21: phase A in its own module (2026-11-21, after the architecture review); B5 and B7 share the exchange step
   (2026-11-21); B6 asks with the template of section 8 (2026-11-22).

Choices of how the project is built and checked:

9. 8 and E.10: the code layout, a package delivered as one zipapp (2026-11-15).
10. E.15: the test layout (2026-11-16); `import-linter` checked once and not kept, because `test_architecture`
    enforces the table; the survivors of mutation not looked at one by one; `mypy` "decided together with the first
    portable command in M3" and never decided (ADR-0013 removes the mention).
11. E.15: "Not done on purpose" in M8: no list of assets with hashes beside `fetch`, no hash of the assets in the
    cache key beyond busybox, no opt-in test against Flathub (the scope of M8 was the user's; these limits are not
    marked).
12. E.20: A4 (layered packages) not in the VM tests, because of size.

## Decision Outcome

None yet. The assistant's view, for the user to weigh: items 3, 5, 8, 9 and 12 came out of reviews the user asked
for and saw; items 1, 2, 6, 10 and 11 are choices made while writing that the user may never have looked at, and 2
and 10 (`mypy`) state a decision still to be taken.
