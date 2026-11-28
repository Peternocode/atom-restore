---
id: ADR-0075
type: decision
status: proposed
decision-makers: [assistant]
tags: [meta, architecture]
amends: ADR-0074
revisit-when: the user answers, or step 1 of M17 is done
---

# ADR-0075: The rules of the inventory checked against their prior art

## Context and Problem Statement

ADR-0074 took the two axes of the inventory from strategic DDD and Wardley maps and asked that they, with the models
of the rest of step 0 (CycloneDX `pedigree`, the fitness functions of *Building Evolutionary Architectures*), be
checked by a search before the rules are final (step 0 of `spec/changes/m17-inventory-of-prior-art/tasks.md`). The
search (`WebSearch`, standard mode, 2026-11-29) confirmed three of the four as written. The fourth, DDD, says one
thing that the sign of a part to look at again does not: a supporting subdomain has no ready-made solution, so
building it in-house is the expected way, not a sign.

## Decision Outcome

Proposed by the assistant (2026-11-29), the user has not answered:

- The two axes and their values stay as ADR-0074 accepted them.
- **The sign of a part to look at again** becomes: `generic` made as `own`; and any part whose source names a
  candidate, a dependency or a model found and not taken (an `own` whose search found one, or a `prior art` whose
  model is itself a tool of the image, such as `du` for the size of a tree). `supporting` made as `own` with nothing
  found is expected, as `core` made as `own` is.
- Until the user answers, step 1 marks both: the parts that are a sign by ADR-0074 and the ones that stay a sign by
  this record, so that the answer changes no value.

### Consequences

- Good: the sign points at what DDD itself calls a waste (a solved problem written again) and at a search that found
  something, not at every supporting part, which would be most of the inventory.
- Bad: a supporting part made as `own` is no longer flagged by its class alone; the search named in its value is what
  holds it, so a value `own` that names no search is as bad as an empty one.

### Confirmation

Pending: step 1 of M17 (the test that fails on an empty value also fails on an `own` that names no search).

## Prior art

- **Strategic DDD**, as Khononov gives it (*What Is Domain-Driven Design?*, O'Reilly, ch. 1 "Analyzing Business
  Domains", https://www.oreilly.com/library/view/what-is-domain-driven/9781492057802/ch01.html; the page refused the
  fetch with 403, so the wording is the one of the search result, not a quotation): generic subdomains are hard but
  solved problems, cheaper to buy or to adopt as open source than to build; supporting subdomains bring no
  competitive advantage and have no ready-made solution, so in-house is reasonable (or outsourcing); the core stays
  in-house, a strategic investment. The same subdomain is core for one business and generic for another. Taken: the
  three values of why, and the build and take advice of each, which is what changes the sign above. Not taken:
  outsourcing (one person and an assistant).
- **Wardley maps** (Wikipedia "Wardley map"; https://www.wardleymaps.com/evolution): the axis of evolution, genesis,
  custom-built, product (+ rental), commodity (+ utility), with the advice to build the first two and to buy or use
  open source for the last two; the other axis is the value chain, anchored by the user need, from visible to
  invisible. Taken: that where a part comes from is an axis apart from its value, and the reading of it: `dependency`
  is a product or commodity, `prior art` and `own` are custom-built (`own` with nothing found is near genesis). Not
  taken: the visibility axis (the inventory is of modules and decisions, not of a value chain), and the evolution of
  a component over time in the market, which is what the axis measures and the inventory does not.
- **CycloneDX `pedigree`** (https://cyclonedx.org/use-cases/pedigree): a component's `ancestors` (what it was derived
  from), `descendants`, `variants` (related, direction unknown), `commits`, `patches` (how it departs from an
  ancestor) and `notes`. Taken: a part made after a model names its ancestor and how it departs from it, which is
  what ADR-0067 already asks ("what is taken from each"). Not taken: the format (an SBOM in JSON or XML), and
  `descendants` and `variants`.
- **Fitness functions** (Ford, Parsons, Kua, *Building Evolutionary Architectures*, ch. 2,
  https://oreilly.com/library/view/building-evolutionary-architectures/9781491986356/ch02.html; through the notes of
  lethain.com): an objective check of an architectural characteristic, atomic (one aspect) or holistic, triggered (by
  a test run, a pipeline) or continual. Taken: the test of step 1 is an atomic, triggered fitness function, run by the
  unit tests and the hook; it checks that a value is there and well-formed, and does not judge the code.

## More Information

ADR-0055, ADR-0067, ADR-0073, ADR-0074, 10.9.
