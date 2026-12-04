"""T-resume on the doubles (7.2, D7, ADR-0014): `restore system` interrupted at any of its changes, before or after
the change is made, and run again, reaches what an uninterrupted run reaches, and neither run removes anything that
the uninterrupted run does not. A crash between two writes of Python itself (not a command) is not modelled here."""
import os
import unittest

try:
    from hypothesis import given, strategies as st
except ImportError:
    raise unittest.SkipTest("Hypothesis is not installed (the virtual environment of development, 4.3)")

import helpers
from fresh_system import Fresh, RestoreWorld

PROGRESS = helpers.POOL + "/.atom-restore-restore"


class Crash(BaseException):
    """The power goes: nothing of the program handles it."""


class CrashingFresh(Fresh):
    """The k-th change of the run crashes, before it is made or after."""

    def __init__(self, world, at=None, after=False):
        super().__init__(world, pool_mounted=True)
        self.at, self.after, self.changes = at, after, 0

    def _change(self, do):
        if self.at is None or not (self.calls and self.calls[-1][1]):
            return do()
        self.changes += 1
        if self.changes - 1 != self.at:
            return do()
        if self.after:
            do()
        raise Crash(self.calls[-1][0])

    def _spawn(self, argv, *, input, text, timeout):
        return self._change(lambda: super(CrashingFresh, self)._spawn(argv, input=input, text=text, timeout=timeout))

    # a pipeline reaches _spawn too (helpers.FakeRunner._spawn_pipe)


def machine():
    """A world of its own for one example; defined here so that the loader does not collect it as a test."""
    class Machine(RestoreWorld):
        def runTest(self):
            pass
    world = Machine()
    world.setUp()
    return world


def tree(world):
    """{path: content} of the whole test root, without the restore's own records."""
    found = {}
    for top, dirs, names in os.walk(world.root):
        rel_top = os.path.relpath(top, world.root)
        if ("/" + rel_top).startswith(PROGRESS):
            dirs[:] = []
            continue
        for name in dirs + names:
            full = os.path.join(top, name)
            rel = os.path.normpath(os.path.join("/", rel_top, name))
            if os.path.islink(full):
                found[rel] = "-> " + os.readlink(full)
            elif os.path.isdir(full):
                found[rel] = "dir"
            else:
                with open(full, "rb") as fh:
                    found[rel] = fh.read()
    return found


def removals(runner):
    return [argv for argv in runner.mutating_calls() if argv[0] == "rm" or argv[:3] == ["btrfs", "subvolume", "delete"]]


def run(at=None, after=False):
    """(world, runner, code of the first run, code of the rerun or None) in a world of its own."""
    world = machine()
    runner = CrashingFresh(world, at, after)
    try:
        first, _ = world.restore(runner)
        code = first.code
    except Crash:
        code = "crash"
    again = None
    if at is not None:
        runner.at, done = None, list(runner.calls)
        second, _ = world.restore(runner)
        again, runner.calls = second.code, done + runner.calls
    return world, runner, code, again


class Reference:
    world = runner = None

    @classmethod
    def get(cls):
        if cls.world is None:
            cls.world, cls.runner, code, _ = run()
            assert code == 0, code
            cls.tree, cls.changes, cls.steps = tree(cls.world), len(cls.runner.mutating_calls()), \
                sorted(cls.world.state()["steps"])
        return cls


class RerunAfterACrash(helpers.TestCase):
    @classmethod
    def tearDownClass(cls):
        if Reference.world is not None:
            Reference.world.doCleanups()

    @given(st.data())
    def test_a_rerun_reaches_the_same_state_and_removes_nothing_more(self, data):
        ref = Reference.get()
        at = data.draw(st.integers(0, ref.changes - 1), label="change")
        after = data.draw(st.booleans(), label="after it is made")
        world, runner, first, again = run(at, after)
        try:
            self.assertEqual(first, "crash", "change %d was not reached" % at)
            self.assertEqual(again, 0, "the rerun after a crash at change %d (%s) did not finish" % (at, runner.calls[-1:]))
            self.assertEqual(sorted(world.state()["steps"]), ref.steps)
            got = tree(world)
            self.assertEqual({p: c for p, c in ref.tree.items() if got.get(p) != c}, {},
                             "the rerun differs from an uninterrupted run (crash at change %d)" % at)
            self.assertEqual([r for r in removals(runner) if r not in removals(ref.runner)], [])
        finally:
            world.doCleanups()
