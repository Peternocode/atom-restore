"""The progress of `restore system` and its steps (spec 7.2, E.21).

The state lives on the pool top level, inside neither `home` nor `var`, because the restore exchanges both.
A step is planned, applied and verified; a step that is recorded as done is skipped, and one whose result is
already there when its turn comes is recorded without being applied, which makes a rerun after a crash safe.
"""
from __future__ import annotations

import json
import os
import sys
from typing import Any, Callable, Dict, List, NamedTuple, Optional

from .context import Context
from .errors import Declined, Failure, VerificationError
from .files import atomic_write

STATE_DIR = ".smartsnap-restore"
FORMAT = 1


class Progress:
    """`<pool>/.smartsnap-restore/state.json`: the chosen backup and one record per finished step."""

    def __init__(self, ctx: Context, pool: str) -> None:
        self.ctx = ctx
        self.directory = os.path.join(pool, STATE_DIR)
        self.path = os.path.join(self.directory, "state.json")
        self.state: Dict[str, Any] = {}

    def load(self) -> Optional[Dict[str, Any]]:
        try:
            with open(self.ctx.host.path(self.path), "rb") as fh:
                state = json.loads(fh.read())
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as exc:
            raise Failure("the restore state %s cannot be read (%s); it records what was done, so it is not "
                          "replaced: look at it, move it away to start over" % (self.path, exc))
        if not isinstance(state, dict) or state.get("format") != FORMAT or not isinstance(state.get("steps"), dict):
            raise Failure("%s is not a restore state of format %d" % (self.path, FORMAT))
        self.state = state
        return state

    def start(self, backup: Dict[str, Any], started: str) -> None:
        self.state = {"format": FORMAT, "backup": backup, "started": started, "steps": {}}
        self.save()

    def save(self) -> None:
        if self.ctx.runner.dry_run:
            return
        directory = self.ctx.host.path(self.directory)
        os.makedirs(directory, mode=0o700, exist_ok=True)
        os.chmod(directory, 0o700)
        atomic_write(self.ctx.host.path(self.path), (json.dumps(self.state, indent=1, sort_keys=True) + "\n").encode(),
                     0o600)

    def done(self, step: str) -> bool:
        return step in self.state.get("steps", {})

    def record(self, step: str, **data: Any) -> None:
        self.state.setdefault("steps", {})[step] = dict(data, done=self.ctx.now().strftime("%Y-%m-%dT%H:%M:%SZ"))
        self.save()

    def data(self, step: str) -> Dict[str, Any]:
        return self.state.get("steps", {}).get(step, {})


class Step(NamedTuple):
    """One step of a phase. `plan` returns the lines to show, empty when there is nothing to do; `verify` looks at
    the system (not at the state) and says whether the result is there; `apply` returns what to record with it."""
    name: str
    plan: Callable[[], List[str]]
    apply: Callable[[], Optional[Dict[str, Any]]]
    verify: Callable[[], bool]


def run_phase(ctx: Context, progress: Progress, title: str, steps: List[Step],
              confirm: Callable[[str], bool]) -> bool:
    """Plan every step that is not done, show the plans, ask once, then apply and verify each in order.
    Returns True when something was applied. In a dry run only the plans are printed."""
    pending = [s for s in steps if not progress.done(s.name)]
    plans = [(s, s.plan()) for s in pending]
    work = [(s, lines) for s, lines in plans if lines]
    for s, lines in plans:
        if not lines:
            progress.record(s.name, skipped="nothing to do")
    if not work:
        return False
    print("%s:" % title)
    for s, lines in work:
        print("  %s  %s" % (s.name, lines[0]))
        for line in lines[1:]:
            print("        %s" % line)
    if ctx.runner.dry_run:
        print("  (dry run: nothing changed)")
        return False
    if not confirm("Do this?"):
        raise Declined("nothing of %s was done" % title.lower())
    for s, _ in work:
        if s.verify():  # done by an earlier run that stopped before recording it
            progress.record(s.name, found="already in place")
            continue
        recorded = s.apply() or {}
        if not s.verify():
            raise VerificationError("step %s did not have its effect; the steps before it are recorded in %s"
                                    % (s.name, progress.path))
        progress.record(s.name, **recorded)
    sys.stdout.flush()
    return True
