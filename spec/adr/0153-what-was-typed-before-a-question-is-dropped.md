---
id: ADR-0153
type: decision
status: accepted
decision-makers: [user]
tags: [cli, restore]
revisit-when: a person or a script answers a question before it is asked and means it
---

# ADR-0153: What was typed before a question is dropped

## Context and Problem Statement

In the restore of 2026-12-14 the person typed during a pause, and the next question took it: `run.log` has `Please
answer n or y.`. A typed `y` would have been taken as the answer to a question not yet read.

## Considered Options

1. Leave it.
2. Flush the input of the terminal before each question (chosen).

## Decision Outcome

Before a question is printed, the input not yet read is discarded (`tcflush`, `TCIFLUSH`): the questions of section 8
and the phrase of `disk enroll`. `getpass` does so by itself.

### Consequences

- Good: only what is typed after the question answers it.
- Bad: an answer typed ahead on purpose is lost.

### Confirmation

`tests/test_ui.py`. The VM tests answer after the question is shown.

## What it assumes of the system

A terminal on Linux; without one nothing is asked (section 8).

## Prior art

Searched 2026-12-14: pacman flushes the input of the terminal before its questions, against a key hit during a
download (pacman-dev, FS#20538); `getpass` of Python flushes too. apt was not looked at.
