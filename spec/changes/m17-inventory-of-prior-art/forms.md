# M17 step 3: the machine-readable parts of the spec

Each place of the spec that a test reads as data, by who writes it, who reads it and which side holds the fact,
read 2026-11-29 from the tests. Its form is decided by ADR-0079: the project's own data is JSON, and no Markdown view
of it is made; ADR-0078, which kept the rules as tables, is replaced. Nothing is rewritten in M17: each row is an
item for after the review of the architecture (step 4), except the sources of the modules, which step 1 wrote as
JSON already. Of the places, the rules are held by the spec and become JSON files of `spec/data/`; the copies of a
fact of the code get one source and a pointer; the D of section 1 stay prose; E.8 and E.22 stay.

## The prior art

- **FIT** (Cunningham, 2002) (searched): tables in a document run as tests through fixtures. Left: the form of the
  rules until ADR-0079.
- **cog** (Ned Batchelder) (searched): generated text inside a document, `cog --check` fails when it is stale (a
  README's `--help`, Simon Willison). Left: no view is generated (ADR-0079).
- **Approval testing** (searched): output compared with an approved file a person reviewed. Kept for the texts that
  a person reads (E.22) and the files of other tools (E.8).
- **Linguist, OpenAPI** (to check): the data as the source. Taken by ADR-0079.

## The places

`forms.json` of this folder: each place, who holds the fact, who reads it, its form after the review.
