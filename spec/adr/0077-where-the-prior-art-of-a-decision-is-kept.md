---
id: ADR-0077
type: decision
status: accepted
decision-makers: [user]
tags: [meta, architecture]
amends: [ADR-0055, ADR-0067]
---

# ADR-0077: Every decision record has its prior art; one found later says so

## Context and Problem Statement

Step 2 of M17 gave the D of section 1, four older decisions of the spec and the records of type `decision` that are
not rejected their why, how and source (`spec/changes/m17-inventory-of-prior-art/decisions.json`). ADR-0074 left to
the user whether every architectural record gets the section `## Prior art` that ADR-0067 asks of the records tagged
`cli`. Two facts bear on it: an accepted record is sealed (ADR-0055), so a section added to an accepted record changes
its fixed part and fails `test_decisions`; and the D of section 1 and the older decisions have no record to hold the
section at all.

## Considered Options

1. **Every record gets the section**, the sealed ones too, and the rule of ADR-0067 holds for every record of type
   `decision`. The D and the older decisions keep theirs in a table.
2. **New records only**: from the next record on; the values of the earlier ones stay in the table of step 2.
3. **The table only**: no record carries the section; one table of all decisions is the source.

## Decision Outcome

Option 1, chosen by the user ("склоняюсь к этому решению", then "Ок" to the mark below, 2026-11-29). The assistant
had proposed option 2 and named the cost of option 1: a section added after the decision reads as if the decision
had stood on what it names, when nobody had looked. The mark answers it:

- An accepted record that had no `## Prior art` gets the section under the heading
  `## Prior art (found after the decision)`, opened by a line that says when it was found and that it is what the
  decision agrees with, not what it stood on. That section may be added and changed after acceptance (it joins the
  parts of ADR-0055 that may change); a section `## Prior art` written with the decision stays sealed.
- A record of type `decision` that is not rejected has one of the two sections (ADR-0067 without its tag `cli`).
  A proposed record has a plain `## Prior art`: it is not decided yet.
- The D of section 1 and the older decisions of the spec keep their values in the table of step 2 until step 4 of
  M17 gives it its place.

### Consequences

- Good: the prior art of every decision is in its record, and a reader sees which was found before and which after.
- Bad: the seal has one more hole, a section anyone may rewrite; it holds a reference, not the decision.
- Bad: many of the added sections say only "nothing found" or "to check", as the inventory found them.

### Confirmation

`tests/test_decisions.py::DecisionLog.test_a_decision_record_names_its_prior_art` and
`tests/test_decisions.py::AcceptedRecordsStayAsAccepted.test_the_fixed_part_ignores_status_links_and_confirmation_and_nothing_else`.

## Prior art

- **The Rust RFCs**: every RFC has "Prior art", from the template on (ADR-0067). Taken: the section in every record.
- **MADR 4.0**: no such section; "More Information" holds links (ADR-0067).
- **Nygard's ADRs**: a reversed or changed decision is a new record, the old one marked superseded (to check). The
  ground of ADR-0055; not taken for this section, which adds a reference and changes no decision.
- **An erratum or a later note in a published paper**: a dated addition marked as such, the original text left as
  it was. Taken: the heading that says the section came after.

## More Information

ADR-0055, ADR-0067, ADR-0073, ADR-0074, ADR-0075, ADR-0076, 10.9.
