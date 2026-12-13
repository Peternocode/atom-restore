"""The questions of `restore system`: the one gate that wants a yes, and the terminal held open after a run
(ADR-0132, E.21)."""
from __future__ import annotations

import argparse
import sys
from typing import Callable, Optional

from . import NAME
from .errors import EXIT_OK
from .progress import APPLIED, Progress
from .ui import LineReader, terminal_line, yes_no

def hold_terminal(args: argparse.Namespace, code: int, line: LineReader = terminal_line) -> None:
    """Step 8 of 10.4 (ADR-0130): the terminal the continuation opens at the login closes when the command ends, so a
    refusal or a failure is read only by the one who was quick. When the entry that opens it asked for it
    (`--hold-terminal`) and `restore system` ends with a code other than 0, say what that means and wait for Enter.
    Without a terminal nothing is asked (section 8)."""
    if code == EXIT_OK or not getattr(args, "hold_terminal", False) or getattr(args, "abandon", False):
        return
    print("The restore stopped here: the lines above say why. Nothing is lost: it goes on from this step when the same "
          "command is run again, and the next login opens it by itself. To stop it for good: sudo %s restore system "
          "--abandon" % NAME, file=sys.stderr)
    line("Press Enter to close this window.")


def _asker(line: LineReader) -> Callable[[str], bool]:
    return lambda question: yes_no(line, question)


GATE_NOTE = ("This is the one question of the restore that wants a yes: after it the phases go on by themselves, the "
             "computer restarts when a phase needs it, and what is chosen on the way is printed, not asked.")


class Asker:
    """ADR-0132: the first yes/no of a restore is `Apply?`; once it is answered yes, nothing is asked again, in this run
    and in the runs after the reboots (the state key `applied`). `choice` is for a question that is a choice and not
    a go-ahead: it is always asked."""

    def __init__(self, line: LineReader, applied: bool = False) -> None:
        self.line, self.applied, self.progress = line, bool(applied), None

    def __call__(self, question: str) -> bool:
        if self.applied:
            return True
        print(GATE_NOTE)
        if not yes_no(self.line, "Apply?"):
            return False
        self.applied = True
        self.attach(self.progress)
        return True

    def choice(self, question: str) -> bool:
        return yes_no(self.line, question)

    def attach(self, progress: Optional[Progress]) -> None:
        """The record of the restore, once there is one: it holds the answer over the reboots."""
        self.progress = progress
        if progress is None:
            return
        if progress.state.get(APPLIED):
            self.applied = True
        elif self.applied:
            progress.state[APPLIED] = True
            progress.save()
