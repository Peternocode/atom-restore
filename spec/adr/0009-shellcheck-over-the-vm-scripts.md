---
id: ADR-0009
type: decision
status: accepted
decision-makers: [user]
tags: [development]
---

# ADR-0009: shellcheck runs over the shell scripts of the VM tests

## Context and Problem Statement

`tools/lint.sh` ran shellcheck over `tools/*.sh` and the hooks, not over `vmtests/*.sh`, which the VM tests run as
root inside the guest. Found by hand in the architecture review of 2026-11-26.

## Decision Outcome

shellcheck runs over `vmtests/*.sh` too; ADR-0021 makes such a gap a failing test.

### Confirmation

`tests/test_lint.py::EveryScriptIsLinted.test_every_shell_script_is_given_to_shellcheck`.
