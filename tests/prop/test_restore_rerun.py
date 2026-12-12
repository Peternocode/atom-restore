"""T-resume on the doubles (7.2, D7, ADR-0014, ADR-0120): `restore system` interrupted at any of its changes, before
or after the change is made, and run again, through the reboots to the end of phase C, reaches what an uninterrupted
run reaches, and neither run removes anything that the uninterrupted run does not. A crash between two writes of
Python itself (not a command) is not modelled here."""
import os
import unittest

try:
    from hypothesis import given, strategies as st
except ImportError:
    raise unittest.SkipTest("Hypothesis is not installed (the virtual environment of development, 4.3)")

import helpers
from fresh_system import RESTORE_HOME, Fresh, RestoreWorld

PROGRESS = helpers.POOL + "/.atom-restore-restore"
BOOT_ID = "/proc/sys/kernel/random/boot_id"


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


FLATPAKS = "org.mozilla.firefox\tflathub\tstable\ncom.example.App\tflathub\tstable\n"  # one app that phase C installs


def machine():
    """A world of its own for one example; defined here so that the loader does not collect it as a test."""
    class Machine(RestoreWorld):
        def runTest(self):
            pass
    world = Machine()
    world.setUp()
    directory = RESTORE_HOME + "/.atom-restore/capture"
    world.put(directory + "/flatpak-system.txt", FLATPAKS)
    files = {}
    for name in os.listdir(world.path(directory)):  # the manifest lists every file with its sha256 (E.2)
        if name != "manifest.json":
            with open(world.path(directory + "/" + name), "rb") as fh:
                files[name] = fh.read()
    helpers.write_bundle(world, RESTORE_HOME, files)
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
            if rel == BOOT_ID:  # the number of the boot is the harness's own: runs differ in how many boots they take
                continue
            if os.path.islink(full):
                found[rel] = "-> " + os.readlink(full)
            elif os.path.isdir(full):
                found[rel] = "dir"
            else:
                with open(full, "rb") as fh:
                    found[rel] = fh.read()
    return found


def outside_the_tree(runner):
    """What no file shows (ADR-0121): the copies of A0 and whether each is pinned, the staged deployment, the kernel
    arguments, the requested packages and the Flatpaks of the double."""
    return {"copies": [c["pinned"] for c in runner.copies], "staged": runner.staged, "kargs": runner.kargs,
            "layered": list(runner.layered), "flatpaks": sorted(runner.flatpaks)}


def removals(runner):
    return [argv for argv in runner.mutating_calls() if argv[0] == "rm" or argv[:3] == ["btrfs", "subvolume", "delete"]]


def finished(world):
    return os.path.exists(world.path(PROGRESS + "/outcome.json"))


def run(at=None, after=False):
    """(world, runner, codes of the runs, the runs) in a world of its own: the command is run again after a crash and
    after each reboot it asked for (a new boot id each time, as a power cut and a reboot both give) until the outcome
    of phase C is written. The k-th change over all the runs is the one that crashes."""
    world = machine()
    runner = CrashingFresh(world, at, after)
    codes = []
    for boot in range(2, 12):
        try:
            out, _ = world.restore(runner)
            codes.append(out.code)
        except Crash:
            codes.append("crash")
            runner.at = None
        if codes[-1] == 0 and finished(world):
            break
        world.put("/proc/sys/kernel/random/boot_id", "boot-%d\n" % boot)
    return world, runner, codes


class Reference:
    world = runner = None

    @classmethod
    def get(cls):
        if cls.world is None:
            cls.world, cls.runner, codes = run()
            assert codes[-1] == 0 and finished(cls.world), codes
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
        world, runner, codes = run(at, after)
        try:
            self.assertIn("crash", codes, "change %d was not reached" % at)
            self.assertTrue(codes[-1] == 0 and finished(world),
                            "the runs after a crash at change %d (%s) did not finish: %s" % (at, runner.calls[-1:], codes))
            self.assertEqual(sorted(world.state()["steps"]), ref.steps)
            got = tree(world)
            self.assertEqual({p: c for p, c in ref.tree.items() if got.get(p) != c}, {},
                             "the rerun differs from an uninterrupted run (crash at change %d)" % at)
            self.assertEqual([r for r in removals(runner) if r not in removals(ref.runner)], [])
            self.assertEqual(outside_the_tree(runner), outside_the_tree(ref.runner),
                             "the rerun left something more or less outside the files (crash at change %d)" % at)
        finally:
            world.doCleanups()
