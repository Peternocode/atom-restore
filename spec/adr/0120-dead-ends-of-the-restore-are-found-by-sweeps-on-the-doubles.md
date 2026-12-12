---
id: ADR-0120
type: decision
status: accepted
decision-makers: [user]
tags: [tests, restore, resume]
amended_by: ADR-0125
revisit-when: the first dead end the sweeps find; or a real run finds a dead end the sweeps did not
---

# ADR-0120: The dead ends of a restore are found by sweeps on the doubles, and its graph is made from them

## Context and Problem Statement

The real restore of M12 (2026-12-09) showed dead ends one at a time, by hand: a copy of A0 with no terminal of the
continuation (Q42, ADR-0118), a continuation that never ends when a run stops anywhere but at C6 (ADR-0119), a closed
terminal that leaves the backup disk open and mounted (2026-12-12), a message after the way back that names no way
forward (`verify_a6`). The user asked (2026-12-12) for a tree of what the person can do at each stage, to see where
something can go wrong, and not as a table drawn by hand.

What exists: `tests/prop/test_restore_rerun.py` (T-resume on the doubles, 7.2, ADR-0014): `restore system` is
crashed before or after any one of its changes and run again; the rerun must reach what an uninterrupted run reaches
and remove nothing more. Read 2026-12-12: it answers every question "y" and presets the identity; it samples 25
changes in the hook's profile although the reference run has 26; **that run stops at the reboot of B9** (the steps
A0 to B8, the last command `systemctl reboot`), so it never reaches phase C, the check after the reboot, `outcome.json`
or the removal of the continuation, which is where Q43 happened; a crash between two writes of Python itself is
not modelled (its docstring); a command that fails (not crashes) is not swept. `tests/test_ui.py` checks the
functions of the dialogue one by one, not the whole restore under wrong answers.

## Decision Outcome

Decided by the user on 2026-12-12: the sweeps on the doubles and the graph made from their results ("да"), then the
graph made on demand and not stored, and the four invariants ("да"). The wording and the form are the assistant's.

1. **Three sweeps on the doubles** (`Fresh`, `tests/fresh_system.py`; no VM, no root, no network), in `tests/prop/`,
   each over the whole set of its points, not a sample, since the whole set is small (26 changes up to the reboot of
     B9, 2026-12-12), and **each going through the reboots**: after one the double gets the next `boot_id` and the
     mounts of the restored subvolumes, as `tests/test_restore_system.py` does for B9, and the run goes on to the end of
     phase C (C5, C6, `outcome.json`, the removal of the continuation); the changes of phase C are swept too:
   - **A crash** before or after each change: the sweep that exists, made exhaustive.
   - **A wrong answer**: the typed lines drawn from `y`, `n`, `q`, an empty line, a number in range and one out of
     range, a word, and the end of input, at each question of the run (the double takes them as `answers=[…]`).
   - **A failing command**: each command of the run, a read or a change, returns an error once, with a line on
     stderr (the double has `fail=`): the network gone, the disk gone, no room.
2. **The invariants**, from the spec (7.2 "Plan first", "Verify each step", "Nothing deleted"; section 8: without
   a terminal the answer is no, exit 4, nothing changed):
   - the run ends with an exit code of section 8 and no exception escapes (a traceback is a bug);
   - a run in which no question was answered yes changes nothing;
   - a failing command ends the run with a code other than 0 and a line that names what failed; the steps before it
     stay recorded;
   - after any end, a rerun with every answer yes reaches the steps and the tree of the uninterrupted run and removes
     nothing more (the invariant of the sweep that exists), **and leaves nothing more in what no file shows**: the
     deployments and their pins, the staged deployment, the kernel arguments, the packages, the Flatpaks equal those
     of the uninterrupted run (added 2026-12-12, at the user's "да", after the sweep found two copies of A0 after a
     crash between `ostree admin deploy` and its record; ADR-0121).
3. **The graph is made from these runs**, by a tool of development (`tools/`), not drawn by hand: a node is the set
   of steps recorded in `state.json` with the reboot that waits; an edge is what ended a run (a change crashed, an
   answer, a command that failed) and the node where the rerun with every answer yes ends; a **dead end** is a node
   from which that rerun does not reach the end of the restore. For the answers the tool takes each question with
   each kind of answer once, the rest of the run being yes. Output: data (JSON, ADR-0079) and a diagram for the
   person; the dead ends listed. It is made on demand and not stored in the spec (the user, 2026-12-12). Each dead end is sorted as CLAUDE.md says: described by the spec or a record (name the
   section, fix the check), an artefact of the double (fix it), or described nowhere (a question to the user).
4. **What the doubles cannot show is a list, kept beside the graph**, each row with the VM test or the check on the
   host that covers it, or "none yet" (the VM tests are 10 to 40 minutes, E.20):
   - a terminal closed (SIGHUP, SIGTERM): Python ends without `finally`, so the backup disk stays open and mounted
     (an experiment, 2026-12-12, in the scratchpad; E.21 promises to close it "also on an error"): none yet;
   - a boot that fails and the way back to the copy of A0 (Q41, ADR-0106, ADR-0108, ADR-0118): none yet;
   - the terminal and the desktop at the login after the last reboot (Q43): none yet;
   - `rpm-ostree` and `flatpak` without a network: the VM runs have none (E.15), the double only fails the command:
     none yet;
   - a second terminal or another user at the login while a run waits for an answer (the lock): not examined;
   - a power cut between two writes of Python itself: not modelled; could be, by crashing at each write of
     `state.json`: not decided;
   - one kill, in the copy of B7, with SIGKILL: `vmtests/test_resume.py`.
5. **Mutation testing grades the sweeps; it does not make their cases.** After the sweeps exist,
   `tools/measure.py mutants` over the modules of the restore (`restore_system.py`, `restore_var.py`, `progress.py`
   are in `[tool.mutmut]`) shows whether a removed check or write survives them; a survivor is a case to add.

### Decided with the record

- The graph is made on demand by the tool and shown; its JSON is not committed to `spec/data/` (a copy would drift from
  the code and the tests it is made from); if a result must be kept, that is decided then.
- The four invariants of item 2 are the right ones.

### Consequences

- Good: dead ends are found by the program's own logic at every commit, in seconds, and the graph shows where
  there is no way out; the new cases come from the sweeps, not from a day on the real machine.
- Bad: the doubles know only what is put into them: a dead end of the real system that no double models stays unseen
  (item 4 lists the known ones); the sweep of answers and of failing commands grows with the number of questions and
  commands; a graph of the double can look complete and be wrong where the double is.

### Confirmation

The sweeps are tests: `tests/prop/test_restore_rerun.py`, `tests/prop/test_restore_answers.py`, `tests/prop/test_restore_failures.py`. The graph tool `tools/graph.py` (`json`, `mermaid`, `dead-ends`; 16 s) has `tests/test_graph.py::NodeTests` and `tests/test_graph.py::MermaidTests`; its first run (2026-12-12): 173 points (54 crashes, 56 answers, 63 failing commands), 15 nodes, 32 edges, no dead end. The list of item 4 is `tests/test_gaps.py`.

## What it assumes of the system

- That Hypothesis is in the virtual environment: checked 2026-12-12, the sweep that exists ran (25 examples, 1.8 s).
- That the reference run on the double ends with code 0, 26 changes and 16 recorded steps: checked 2026-12-12 by
  `Reference.get()`; it ends at the reboot of B9 (A0 to B8), so phase C is not in it.
- That `Fresh.restore(answers=…)` takes any typed line, `True` and `False` for `y` and `n`, and answers the end of
  input when the list is empty: read from `tests/fresh_system.py`, 2026-12-12; not run with other lines.
- That the double answers as the recordings of the base VM image do (E.19, E.21): its docstring says so; the only
  comparison with the real system for an interruption is `vmtests/test_resume.py`, one kill point.
- Checked in part: a test puts the second `boot_id` and runs the restore again to B9's check
  (`tests/test_restore_system.py`, 2026-12-12, read); not checked: that the double can carry a run through to the end
  of phase C (C1, C2, C5, C6 need the exchanged subvolumes mounted), nor whether `fail=` can fail a read as well as a
  change.
- What else acts on the same resource: nothing in a run of the tests (a world of its own for each example); on the
  real machine see item 4.

## Prior art

- Why: supporting; how: prior art.
- **SQLite** ([how it is tested](https://www.sqlite.org/testing.html)): crash tests that simulate the loss of power,
  and tests of I/O errors where the point of failure is moved up one operation at a time until the test runs to the
  end without a failure; the integrity of the database is checked after each. Taken: the sweep of the point of failure
  over the whole run and a check after every run. Not taken: torn writes and garbage in sectors (the model has
  commands, not sectors).
- **Crash-only software** ([Candea and Fox, HotOS IX, 2003](https://www.usenix.org/conference/hotos-ix/crash-only-software)):
  stop is a crash and start is recovery, so the one path to test is recovery from a crash. Taken: the rerun is the
  recovery, and the invariant is that it reaches the end.
- **Failpoints** (the Rust [`fail`](https://docs.rs/fail/latest/i686-unknown-linux-gnu/src/fail/lib.rs.html) crate):
  named points in the code where a test makes a fault. Not taken: points in the program; the commands of the runner
  are the points, so the program does not change.
- **Crash consistency of databases** ([OSDI 2014](https://www.ece.iastate.edu/%7Emai/docs/papers/2014_OSDI_DB.pdf)):
  faults at every possible point of a workload, and the finding that not every point is equally likely to find a
  failure. Taken: every point. Not taken: the speed-up that picks the likely points, since 52 runs are quick.
- **Hypothesis** (ADR-0014, already used): the generated answers of item 1 are its strategies.
- Not found: a source that builds the graph of an interrupted procedure from the runs of a sweep; that is the
  assistant's. Not checked: model checkers (TLA+, TLC) build the graph of reachable states by exploring a model; to be
  read before the tool is written.

## More Information

ADR-0014 (property tests), ADR-0022 (the mutated modules), ADR-0079 (own data is JSON), ADR-0118, ADR-0119; 7.2, 8,
E.15, E.20, E.21; `tests/prop/test_restore_rerun.py`, `tests/fresh_system.py`, `vmtests/test_resume.py`; Q41 to Q45.
