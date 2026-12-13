---
id: ADR-0130
type: decision
status: accepted
decision-makers: [user]
tags: [restore, terminal, ux]
revisit-when: a terminal emulator or `xdg-terminal-exec` is found that keeps the window by itself, or a person reports the held window as in the way
---

# ADR-0130: A refusal in the terminal of the continuation ends with words and waits for Enter

## Context and Problem Statement

Step 8 of M12 (10.4, decided by the user after the real restore of 2026-12-09): a refusal must not end in a closed
terminal. The terminal that the autostart entry opens (`xdg-terminal-exec -- sudo <copy> restore system ...`, ADR-0118)
closes when the command ends, so the one who was not quick never reads why. The step names the outcome (what stopped,
that the same command continues, Enter to close); the details below were chosen by the assistant, unasked.

## Decision Outcome

`restore_system.hold_terminal`, called by `cli.main` after the error is printed:

- only when the entry asks for it with the hidden flag `--hold-terminal` (added by `progress.continuation_command`;
  accepted by the user 2026-12-13 over a guess from the path of the program); a command typed by hand keeps its shell;
  not with `--abandon`;
- only for a code other than 0, and only with a terminal (nothing is asked without one, section 8);
- the text says that nothing is lost, that the same command goes on from this step and that the next login opens it,
  names `--abandon`, then asks `Press Enter to close this window.`

### Confirmation

`tests/test_restore_system.py::HoldTerminalTests`; `vmtests/test_full_pool.py` answers the Enter after a refusal.

## What it assumes of the system

The entry runs the command that `continuation_command` builds (ADR-0118; `test_continue` reads it on the VM, 2026-12-13).
Not checked: the behaviour on a terminal emulator other than the one of the VM base.

## Prior art

Searched 2026-12-13. Emulators hold a window by a flag (kitty `--hold`, Konsole `--hold` or `--noclose`); the flags differ
and `xdg-terminal-exec` documents none, so a portable hold is made by the command itself (`read` at the end of a wrapper,
`exec bash` as the other known way). Taken: the command holds its own window, as a wrapper script does. Not taken: an
emulator flag (not portable; the entry does not know the emulator), `exec bash` (leaves a root shell the person did not ask for).
Sources: [kitty launch](https://sw.kovidgoyal.net/kitty/launch/), [Arch forum thread](https://bbs.archlinux.org/viewtopic.php?id=244651).
