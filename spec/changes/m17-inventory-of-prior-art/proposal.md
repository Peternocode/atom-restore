# M17: the inventory of prior art

The folder of one change (ADR-0048, ADR-0058). The spec outside this folder says what is true now; this folder says
what M17 will record, and how far it has got.

## Why

The main decisions of the project are the user's and are written clearly; the levels below them are partly hidden.
Code written without a reference reads as a claim that nobody wrote such a thing before, which is mostly not so
(ADR-0073). The inventory makes visible where the project creates its value and where it takes what exists, whole
or as a model (ADR-0067), so that what has neither can be found and decided on.

## What changes

- Every module of the program gets its source, and an empty one fails a test (step 1).
- The machine-readable parts of the spec get a form chosen by who writes and who reads them (step 2).

## What does not change

The code, until the review of the architecture decides what to rewrite (step 3).

## Status

Steps 0 and 1 done 2026-11-29; the steps and their state are in `tasks.md`.
