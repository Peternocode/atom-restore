# M17 step 3: the machine-readable parts of the spec

Each place of the spec that a test reads as data (the column "Read by a test" of `spec/README.md`): who writes it,
who reads it, which side holds the fact, its prior art and the form the assistant proposes (ADR-0078, proposed).
The places the plan named, and two that steps 1 and 2 added (the sources of the modules in E.10, the D of section 1).
Read 2026-11-29 from the tests; nothing is rewritten in M17.

## The prior art

- **FIT** (Ward Cunningham, 2002; Mugridge and Cunningham, *Fit for Developing Software*, 2005) (searched): examples
  written as tables in an HTML document by the people who know the domain; fixtures written by developers connect
  them to the system; a run gives back the document with each cell marked. Concordion does the same with marked-up
  specifications (to check: the search found nothing on it).
- **doctest** (searched): the examples of a text are run and must give the output shown. MyST's machine blocks (to
  check: not found).
- **cog** (Ned Batchelder) (searched): the generator is written inside the document, in comments, and its output
  follows it in the same file; `cog -r` rewrites the output, `cog --check` fails when a run would change the file,
  which is how a README's `--help` is kept equal to the program's in CI (Simon Willison).
- **Approval testing** (ApprovalTests; golden master) (searched): the output is compared with an approved file that a
  person reviewed; a change fails with a diff, and the new output becomes approved only when a person accepts it.
- **OpenAPI** (to check): the description of the interface is the source; the documentation and clients are
  generated from it. **Linguist**: `languages.yml` defines the languages; that its documentation is generated from it
  was not confirmed by the search, so it is not used as a model here.

## Three kinds of place

The places differ in which side holds the fact, and the form follows from that:

1. **A rule for the code** (the spec holds the fact, the code must obey it): the spec is already the source, and a
   table read by a test is FIT's form. Nothing is generated: the code is not a view of the table.
2. **A copy of a fact of the code** (the code holds the fact that runs; the spec repeats it for people; a test holds
   the two equal): two places of one fact, which is where the user's first view applies (the data as the source,
   the view for people generated from it). cog's form: the view generated from the data, a check that fails when it
   is stale.
3. **An approved output** (the spec shows the bytes a file must have; the code renders them): approval testing, the
   spec being the approved file that a person reviews.

| Place | Kind | Written by | Read by | Prior art | Proposed form |
|---|---|---|---|---|---|
| E.10 the module table | rule | hand | `test_architecture` (imports allowed) | FIT; import-linter's `layers` and `forbidden` contracts (searched) | keep; candidate: generate an import-linter configuration from it in the development zone (step 2, ADR-0013) |
| E.10 the owners of commands | rule | hand | `test_architecture` (who builds a command) | FIT | keep |
| E.10 the sources of the modules | rule | hand | `test_architecture` (no value empty) | FIT; fitness functions (ADR-0075) | keep |
| 1 the D | rule | the user | `test_architecture` (what `core` may name) | FIT | keep |
| 7 the steps A1 to C5 | rule | hand | `test_spec` (each step named by a unit test) | FIT; a traceability matrix of requirements and tests (to check) | keep |
| 9 the named tests T-* | rule | hand | `test_spec` (each in a test file, or its result recorded) | the same | keep |
| `spec/README.md` the index | rule | hand | `test_spec` (files, headings, who reads what), `tools/nav.py` (the note of a module) | FIT; the sections column could be generated from the headings (cog) | keep: the column "read when" is a judgement, not a copy; the column of sections is a copy of the headings (see below) |
| E.23 the rules of the program (name, reason, unless, when) | copy | hand, twice: the table and `differences.PROGRAM_RULES` | `test_differences` (equal) | cog | generated from `differences.PROGRAM_RULES`, with a check of staleness (question 1) |
| 8 the synopsis | copy | hand, twice: the block and `cli.build_parser` | `test_spec` (commands, arguments, options) | cog, the `--help` of a README kept by `cog --check` (searched) | generated from the parser (question 1) |
| 8 the exit codes | copy | hand, twice: the sentence and `errors.EXIT_*` | `test_spec` (equal) | cog | generated, or kept: one sentence (question 1) |
| E.15 the mutated modules | copy | hand, twice: E.15 and `only_mutate` of `pyproject.toml` | `test_measure` (equal) | cog; one fact, one place (rule 1 of the spec) | E.15 points to `pyproject.toml` instead of listing; the test then checks that the list is the modules of data safety by their rule (ADR-0022) |
| E.8 the generated files | approved output | hand | `test_spec` (byte for byte) | approval testing (searched) | keep: the spec is the approved file |
| E.22 the README of the disk | approved output | hand | `test_spec` (byte for byte) | approval testing | keep |

## What it shows

- Seven places are rules for the code, and for them the spec is already the source; generating them would
  turn the decision into a view of the code. The user's first view holds where the same fact is written twice:
  four places (two more are approved outputs), all of them a copy of the code (E.23, the synopsis, the exit codes, E.15).
- **Question 1, the user's** (ADR-0078): for a copy of a fact of the code, may the spec's table be generated from the
  code, with a check that fails when it is stale? CLAUDE.md says the spec is the only source of decisions: in a
  generated table the decision is still read in the spec, but it is written in the code. The alternatives are a data
  file read by both (the program would pack it, 4.3) or the copy kept as now, held equal by its test.
- The generated part of the index (the sections of each file) is the same kind of copy, of the headings; it is held
  by `test_spec` today and is small.
- The tool: cog is the model; the check can be a unit test of the standard library (the hook runs without the
  virtual environment, 4.3), cog itself a candidate of the development zone for the rewriting.
