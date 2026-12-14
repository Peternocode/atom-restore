"""Talking to the person at the terminal (section 8, "How a command asks")."""
from __future__ import annotations

import sys
import termios
from typing import Callable, Dict, List, Optional, TypeVar

# One line typed by the person for a question, or None: no terminal, end of input, or Ctrl-C.
LineReader = Callable[[str], Optional[str]]
T = TypeVar("T")

YES_NO = {"y": True, "yes": True, "n": False, "no": False}
APPLY = {"y": "y", "yes": "y", "n": "n", "no": "n", "q": "q", "quit": "q"}


def discard_typed() -> None:
    """Drop what was typed while nothing was asked: it would answer the question that comes (ADR-0153). Before the
    question is printed, so that no answer to it is lost."""
    try:
        termios.tcflush(sys.stdin, termios.TCIFLUSH)
    except (termios.error, AttributeError, TypeError, ValueError, OSError):  # no terminal under it: nothing to drop
        pass


def terminal_line(question: str) -> Optional[str]:
    """Ask on stderr and read one line from a terminal. Nothing is asked without one (section 8)."""
    if not sys.stdin or not sys.stdin.isatty():
        return None
    discard_typed()
    print(question, end=" ", file=sys.stderr, flush=True)
    try:
        line = sys.stdin.readline()
    except KeyboardInterrupt:
        print(file=sys.stderr)
        return None
    return line.strip() if line else None


def answer(line: LineReader, question: str, answers: Dict[str, T], default: Optional[T]) -> Optional[T]:
    """The answer to one question; an empty line is `default`, anything not offered asks again. None: stop."""
    while True:
        typed = line(question)
        if typed is None:
            return None
        typed = typed.lower()
        if typed == "" and default is not None:
            return default
        if typed in answers:
            return answers[typed]
        print("Please answer %s." % " or ".join(sorted({k for k in answers if len(k) == 1})), file=sys.stderr)


def yes_no(line: LineReader, question: str) -> bool:
    """A yes/no question with no default (ADR-0134): an empty line asks again; the end of input is no."""
    return bool(answer(line, question + " [y/n]", YES_NO, None))


def confirm(question: str, assume_yes: bool = False) -> bool:
    """Ask on the terminal. Without a terminal and without --yes the answer is no: nothing is assumed."""
    return assume_yes or yes_no(terminal_line, question)


def choose(line: LineReader, count: int, show: Callable[[], List[str]], toggle: Callable[[int], None],
           answered: bool = False) -> bool:
    """The template of choices (section 8). `show` gives the lines of the table, its items numbered 1..`count`;
    `toggle(n)` switches item n. `answered`: the answers come from an earlier run, so only the final question is
    asked. True: apply; False: stop without a change (`q`, Ctrl-C, end of input, no terminal)."""
    _print(show())
    if count == 0:
        return yes_no(line, "Apply?")
    if not answered:
        accepted = answer(line, "Take these? [Y/n]", YES_NO, True)
        if accepted is None:
            return False
        if accepted:
            return True
    else:
        print("(the answers of an earlier run)")
    while True:
        if not answered and not _edit(line, count, show, toggle):
            return False
        answered = False
        final = answer(line, "Apply? [y/n/q]", APPLY, None)
        if final in (None, "q"):
            return False
        if final == "y":
            return True


def _edit(line: LineReader, count: int, show: Callable[[], List[str]], toggle: Callable[[int], None]) -> bool:
    """Toggle items by number until an empty line. False: stop."""
    while True:
        typed = line("Numbers to switch (1-%d), an empty line ends:" % count)
        if typed is None:
            return False
        if not typed.strip():
            return True
        words = typed.replace(",", " ").split()
        numbers = [int(w) for w in words if w.isdigit() and 1 <= int(w) <= count]
        if len(numbers) != len(words):
            print("Please give numbers from 1 to %d." % count, file=sys.stderr)
            continue
        for n in numbers:
            toggle(n)
        _print(show())


def _print(lines: List[str]) -> None:
    for text in lines:
        print(text)
    sys.stdout.flush()
