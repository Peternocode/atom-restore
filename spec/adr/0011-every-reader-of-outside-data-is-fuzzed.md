---
id: ADR-0011
type: decision
status: accepted
decision-makers: [user]
tags: [development, disk-format]
---

# ADR-0011: Every reader of outside data is fuzzed or exempted with a reason

## Context and Problem Statement

The table of fuzzed readers (E.15) was chosen by hand ("readers with recorded output") and missed the readers of the
backup disk. A list that is complete only by care becomes incomplete unnoticed.

## Decision Outcome

A test finds the readers by name (`parse_*`, `read_*`) and by what they parse (`json.loads`, `tarfile`, `tomllib`,
`configparser`) and fails on one that is neither a row of the fuzzer nor an exemption with its reason. The naming
rule goes into E.10.

### Confirmation

`tests/test_architecture.py::FuzzedReaders` (every reader a row or an exemption, every module with rows
runs them, and the finder itself).

## Prior art (found after the decision)

Found in the inventory of M17 (2026-11-29), after the decision: what the decision agrees with, not what it stood on.

- Why: supporting; how: prior art.
- Fuzzing of parsers (OSS-Fuzz, Atheris) (to check); the fuzzer itself standard library only.
