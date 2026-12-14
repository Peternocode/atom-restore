"""The progress of `restore system` and its steps (spec 7.2, E.21).

The state lives on the pool top level, inside neither `home` nor `var`, because the restore exchanges both.
A step is planned, applied and verified; a step that is recorded as done is skipped, and one whose result is
already there when its turn comes is recorded without being applied, which makes a rerun after a crash safe.
"""
from __future__ import annotations

import json
import os
import contextlib
import sys
import time
from typing import Any, Callable, Dict, Iterator, List, NamedTuple, Optional, Tuple

from . import NAME
from . import history, store
from .blackbox import BlackBox, open_box
from .config import Config
from .context import Context, mv_has_exchange, subvolume_info
from .errors import Declined, Failure, PreconditionError, ProgramError, VerificationError
from .files import atomic_write
from .ui import LineReader, choose
from .text import aside_stamp, stored_time, warn

STATE_DIR = f".{NAME}-restore"
FORMAT = 1


RUN_LOG = "run.log"
ABANDON_HINT = "to stop this restore: sudo %s restore system --abandon" % NAME


def record_directories(ctx: Context) -> List[Tuple[str, str]]:
    """[(real path, path shown)] of where the record of a restore can be, before the disk is read: the pool of the
    configuration when there is one (on a fresh system the pool is named by the backup disk, so there is none), the
    directory the running tool is in when it is the copy in the pool (what the continuation runs), and the default
    pool (ADR-0118, ADR-0119)."""
    found = []
    here = os.path.dirname(os.path.realpath(sys.argv[0])) if sys.argv and sys.argv[0] else ""
    if os.path.basename(here) == STATE_DIR:
        found.append((here, here))
    for pool in ([ctx.cfg.pool] if ctx.cfg is not None else []) + [Config().pool]:
        shown = os.path.join(pool, STATE_DIR)
        if shown not in [s for _, s in found]:
            found.append((ctx.host.path(shown), shown))
    return found


def record_directory(ctx: Context, name: str = "state.json") -> Optional[Tuple[str, str]]:
    """The first of `record_directories` that holds the file `name`, as (real path, path shown), or None."""
    return next((d for d in record_directories(ctx) if os.path.exists(os.path.join(d[0], name))), None)


class Progress:
    """`state.json` in the restore's directory in the pool: the chosen backup and one record per finished step."""

    def __init__(self, ctx: Context, pool: str) -> None:
        self.ctx = ctx
        self.directory = os.path.join(pool, STATE_DIR)
        self.path = os.path.join(self.directory, "state.json")
        self.state: Dict[str, Any] = {}
        self.box: Optional[BlackBox] = None

    def open_box(self, setting: str, pool: str) -> None:
        """Start the black box of this run, if the configuration asks for one (ADR-0117); say where it is."""
        self.box = open_box(self.ctx, setting, pool)
        if self.box:
            print("Black box: the history of this run is copied to %s" % self.box.root)
            self.copy_to_box()

    def copy_to_box(self) -> None:
        """A copy of the run's directory in the black box: after each step, before a reboot and at the end."""
        started = self.state.get("started")
        if self.box and started:
            try:
                history.export(self.ctx, self.ctx.host.path(os.path.join(self.directory, history.FILE_NAME)))
            except (ProgramError, OSError) as exc:
                warn("the history of commands is not in this copy (%s)" % exc)
            begun = time.monotonic()
            self.box.copy(self.directory, "".join(c for c in started if c.isalnum()))
            note("black box copy: %.1f s" % (time.monotonic() - begun))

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
        atomic_write(self.ctx.host.path(self.path), store.dumps(self.state),
                     0o600)

    def done(self, step: str) -> bool:
        return step in self.state.get("steps", {})

    def record(self, step: str, **data: Any) -> None:
        self.state.setdefault("steps", {})[step] = dict(data, done=stored_time(self.ctx.now()))
        self.save()
        note("step %s recorded" % step)
        self.copy_to_box()

    def data(self, step: str) -> Dict[str, Any]:
        return self.state.get("steps", {}).get(step, {})


# --- the text of the run (ADR-0116) -----------------------------------------------------------------------------

class _Tee:
    """A stream that passes everything to the stream under it and to the log of the run. The rewritten line of the
    progress of a transfer (a carriage return, an escape) is shown and not logged (ADR-0115)."""

    def __init__(self, under: Any, log: "RunLog") -> None:
        self.under, self.log = under, log

    def write(self, text: str) -> int:
        count = self.under.write(text)
        if "\r" not in text and "\033" not in text:
            self.log.add(text)
        return count

    def __getattr__(self, name: str) -> Any:
        return getattr(self.under, name)


class RunLog:
    """What `restore system` prints, appended to `run.log` in the restore's directory of the pool, each run under a
    header with the time and the command, as apt's `term.log` does. The pool is known only after the disk is read,
    so the text before that is held and written at `attach`. A failure to write is said once and stops nothing.

    Each line of the file starts with the seconds since the run started, by the monotonic clock, so that a pause can be
    seen in it and a clock that is set does not bend it (ADR-0151)."""

    def __init__(self, ctx: Context, clock: Callable[[], float] = time.monotonic) -> None:
        self.ctx, self.clock = ctx, clock
        self.started = clock()
        self.line_start = True
        self.held: List[str] = []
        self.path: Optional[str] = None
        self.failed = False

    @contextlib.contextmanager
    def recording(self) -> Iterator["RunLog"]:
        out, err = sys.stdout, sys.stderr
        sys.stdout, sys.stderr = _Tee(out, self), _Tee(err, self)
        try:
            yield self
        finally:
            sys.stdout, sys.stderr = out, err

    def attach(self, directory: str, command: str) -> None:
        """Start the file of this run: the header, then what was printed before the pool was known."""
        if self.ctx.runner.dry_run or self.path is not None or self.failed:
            return
        real = self.ctx.host.path(directory)
        try:
            os.makedirs(real, mode=0o700, exist_ok=True)
            self.path = os.path.join(real, RUN_LOG)
            fd = os.open(self.path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            os.close(fd)
        except OSError as exc:
            self.failed = True
            warn("the text of this run is not kept (%s: %s)" % (RUN_LOG, exc))
            return
        held, self.held = self.held, []
        self._write("\n=== %s  %s ===\n" % (stored_time(self.ctx.now()), command) + "".join(held))

    def add(self, text: str) -> None:
        text = self._stamped(text)
        if self.path is None:
            if not self.failed:
                self.held.append(text)
        else:
            self._write(text)

    def note(self, text: str) -> None:
        """A line for the file only, on a line of its own."""
        self.add(("" if self.line_start else "\n") + "-- %s\n" % text)

    def _stamped(self, text: str) -> str:
        stamp, out = "[%8.1f] " % (self.clock() - self.started), []
        for part in text.splitlines(True):
            out.append(stamp + part if self.line_start and part != "\n" else part)
            self.line_start = part.endswith("\n")
        return "".join(out)

    def _write(self, text: str) -> None:
        try:
            with open(self.path, "a", encoding="utf-8") as fh:
                fh.write(text)
        except OSError as exc:
            self.path, self.failed = None, True
            warn("the text of this run is no longer kept (%s: %s)" % (RUN_LOG, exc))


def note(text: str) -> None:
    """A line for the log of the run that is recording, if one is; nothing is shown."""
    if isinstance(sys.stdout, _Tee):
        sys.stdout.log.note(text)


def noted_answers(line: LineReader) -> LineReader:
    """`line`, with what was typed put into the log: without it the wait for the person looks like work."""
    def read(question: str) -> Optional[str]:
        typed = line(question)
        note("answered: %s" % ("nothing" if typed is None else repr(typed)))
        return typed
    return read


def attach_run_log(progress: "Progress") -> None:
    """Called once the pool is known: the log of the running command, if one is recording, goes to its directory."""
    if isinstance(sys.stdout, _Tee):
        sys.stdout.log.attach(progress.directory, progress.state.get("command", ""))


class Step(NamedTuple):
    """One step of a phase. `plan` returns the lines to show, empty when there is nothing to do; `verify` looks at
    the system (not at the state) and says whether the result is there; `apply` returns what to record with it;
    `why` says what the last `verify` found missing, for the error when the result is not there after `apply`."""
    name: str
    plan: Callable[[], List[str]]
    apply: Callable[[], Optional[Dict[str, Any]]]
    verify: Callable[[], bool]
    why: Callable[[], str] = lambda: ""


APPLIED = "applied"  # in the state: the `Apply?` of the first run was answered yes (ADR-0132)


def confirm_choices(progress: Progress, key: str, line: LineReader, count: int, show: Callable[[], List[str]],
                    toggle: Callable[[int], None], preset: bool, what: str, flags: str) -> None:
    """The template of section 8 for a step of `restore system`, which can be resumed: when an earlier run stored its
    answers under `key` and the flags of this run (`preset`) change none, only `Apply?` is asked again. Declined
    when the person stops; storing the answers is the caller's, after its own checks. After the go-ahead of the first run
    (`applied`) the rules settle the choices: the table is printed, with how to change it, and nothing is asked
    (ADR-0132)."""
    if progress.state.get(APPLIED):
        for text in show():
            print(text)
        print("These are applied as printed (the rules of the spec settled them). To change one, stop now (Ctrl-C), "
              "nothing of %s is done yet, and run the same command with %s." % (what, flags))
        return
    if not choose(line, count, show, toggle, key in progress.state and not preset):
        raise Declined("nothing of %s was done; the choices can also be given with %s" % (what, flags))


def run_phase(ctx: Context, progress: Progress, title: str, steps: List[Step],
              confirm: Optional[Callable[[str], bool]]) -> bool:
    """Plan every step that is not done, show the plans, ask once, then apply and verify each in order.
    Returns True when something was applied, in a dry run when something would be. In a dry run only the plans are
    printed. `confirm` None: the plan
    was shown and confirmed already (the template of section 8), so it is neither printed nor asked again."""
    pending = [s for s in steps if not progress.done(s.name)]
    plans = [(s, s.plan()) for s in pending]
    work = [(s, lines) for s, lines in plans if lines]
    for s, lines in plans:
        if not lines:
            progress.record(s.name, skipped="nothing to do")
    if not work:
        return False
    if confirm is not None:
        print("%s:" % title)
        for s, lines in work:
            print("  %s  %s" % (s.name, lines[0]))
            for line in lines[1:]:
                print("        %s" % line)
        if ctx.runner.dry_run:
            print("  (dry run: nothing changed)")
            return True
        if not confirm("Do this?"):
            raise Declined("nothing of %s was done" % title.lower())
    for s, _ in work:
        note("step %s begins" % s.name)
        if s.verify():  # done by an earlier run that stopped before recording it
            progress.record(s.name, found="already in place")
            continue
        recorded = s.apply() or {}
        if not s.verify():
            found = s.why()
            raise VerificationError("step %s did not have its effect%s; the steps before it are recorded in %s"
                                    % (s.name, " (%s)" % found if found else "", progress.path))
        progress.record(s.name, **recorded)
    sys.stdout.flush()
    return True


def subvolume_id(ctx: Context, path: str) -> Optional[int]:
    """The id of the subvolume at `path`; None when nothing is there. A path that is there and cannot be read (the
    command fails, or it is not a subvolume) stops the run: a failed read is not an absence (ADR-0123)."""
    if not os.path.lexists(ctx.host.path(path)):
        return None
    info = subvolume_info(ctx.runner, path)
    if info is None:
        raise PreconditionError("cannot read the subvolume id of %s (`btrfs subvolume show` failed, or it is not a "
                                "subvolume); nothing of this step was changed; run the restore again" % path)
    return int(info["Subvolume ID"])


def exchange_step(ctx: Context, progress: Progress, step: str, name: str) -> Step:
    """Exchange `<pool>/<name>.restored` with the live `<pool>/<name>`, then the old one becomes
    `<name>.before-restore.<time>`: B5 for `home` (7.4) and the same for `var` (7.5). The ids and the kept name are
    recorded under `exchange_<name>` before anything moves, so a rerun decides by which id the name has now (7.2)."""
    pool = ctx.cfg.pool
    live, restored = os.path.join(pool, name), os.path.join(pool, name + ".restored")
    key = "exchange_" + name

    def record() -> Dict[str, Any]:
        ex = progress.state.get(key)
        if not ex:
            ex = {"old": subvolume_id(ctx, live), "new": subvolume_id(ctx, restored),
                  "aside": os.path.join(pool, "%s.before-restore.%s" % (name, aside_stamp(ctx.now())))}
            progress.state[key] = ex
            progress.save()
        return ex

    def plan() -> List[str]:
        return ["exchange %s and %s while mounted (mv -T --exchange); the old one is kept as %s.before-restore.<time>"
                % (restored, live, name)]

    def verify() -> bool:
        ex = progress.state.get(key)
        return bool(ex) and subvolume_id(ctx, live) == ex["new"] and subvolume_id(ctx, ex["aside"]) == ex["old"]

    def apply() -> Dict[str, Any]:
        ex = record()
        if subvolume_id(ctx, live) != ex["new"]:
            if mv_has_exchange(ctx.runner):
                ctx.runner.run(["mv", "-T", "--exchange", restored, live], mutating=True)
            else:  # two renames; the moment without the name is harmless on a running system (7.4)
                ctx.runner.run(["mv", "-T", live, ex["aside"]], mutating=True)
                ctx.runner.run(["sync", "-f", pool], mutating=True)
                ctx.runner.run(["mv", "-T", restored, live], mutating=True)
            ctx.runner.run(["sync", "-f", pool], mutating=True)
        if os.path.lexists(ctx.host.path(restored)) and subvolume_id(ctx, restored) == ex["old"]:
            ctx.runner.run(["mv", "-T", restored, ex["aside"]], mutating=True)
            ctx.runner.run(["sync", "-f", pool], mutating=True)
        return ex
    return Step(step, plan, apply, verify)
