---
id: ADR-0077
type: decision
status: proposed
decision-makers: [assistant]
tags: [meta, architecture]
revisit-when: the user answers whether every architectural record gets `## Prior art`, or step 3 of M17 is done
---

# ADR-0077: Where the prior art of an architectural decision is kept

## Context and Problem Statement

Step 2 of M17 gave the D of section 1, four older decisions of the spec and the 59 records of type `decision` that
are not rejected their why, how and source (`spec/changes/m17-inventory-of-prior-art/decisions.json`). ADR-0074 left to
the user whether every architectural record gets the section `## Prior art` that ADR-0067 asks of the records tagged
`cli`. Two facts bear on it: an accepted record is sealed (ADR-0055), so a section added to one of the 49 accepted
records changes its fixed part and fails `test_decisions`; and the D of section 1 and the older decisions have no
record to hold the section at all.

## Considered Options

1. **Every record gets the section**, the sealed ones too: `## Prior art` joins the parts that may change after
   acceptance (as `### Confirmation` did, ADR-0055), and the rule of ADR-0067 holds for every record of type
   `decision`. The D and the older decisions keep theirs in a table.
2. **New records only**: from the next record on, every record of type `decision` has the section (the test of
   ADR-0067 loses its tag `cli`); the values of the earlier ones stay in the table of step 2, whose form step 3
   decides.
3. **The table only**: no record carries the section; one table of all decisions is the source, and a view per
   record, if any, is generated (the user's first view of step 3).

## Decision Outcome

Proposed by the assistant (2026-11-29), for the user to choose: option 2. It changes no sealed record (the test of
ADR-0067 only loses its tag), it puts the prior art where a decision is made from now on (which is where ADR-0067 found it was
missing), and it leaves the earlier values in one table that step 3 gives a form along with the other
machine-readable parts. Option 1 rewrites 49 accepted records for values already in the table; option 3 may be where
step 3 leads, and option 2 does not block it.

Until the user answers, the values of step 2 stay in the file of the change, and no test reads it.

### Consequences

- Good: no record is reopened; the rule of ADR-0067 grows by one tag removed.
- Bad: two places for the same kind of value, the records from now on and the table for the earlier ones, until
  step 3 joins them.

### Confirmation

Pending: the answer of the user.

## Prior art

- **The Rust RFCs**: every RFC has "Prior art", from the template on (ADR-0067). Taken in option 2: from now on.
- **MADR 4.0**: no such section; "More Information" holds links (ADR-0067).
- **Nygard's ADRs**: a reversed or changed decision is a new record, the old one marked superseded (to check). The
  ground of ADR-0055, and why option 1 needs a change of the sealed part.

## More Information

ADR-0055, ADR-0067, ADR-0073, ADR-0074, ADR-0075, ADR-0076, 10.9.
