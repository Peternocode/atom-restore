"""The restore on the doubles, run again and again to its end (ADR-0120): the world, what a run leaves, and the chain of
runs through the crashes and the reboots, shared by the sweeps of `tests/prop/`. Spec E.15."""
import os

import helpers
from fresh_system import RESTORE_HOME, Fresh, PowerCut, RestoreWorld

PROGRESS = helpers.POOL + "/.atom-restore-restore"
BOOT_ID = "/proc/sys/kernel/random/boot_id"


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


def differences(expected, got):
    """The paths that differ either way: what the expected tree has and `got` lacks or has otherwise, and what `got`
    has more."""
    return sorted(p for p in set(expected) | set(got) if expected.get(p) != got.get(p))


def outside_the_tree(runner):
    """What no file shows (ADR-0121): the copies of A0 and whether each is pinned, the staged deployment, the kernel
    arguments, the requested packages and the Flatpaks of the double."""
    return {"copies": [c["pinned"] for c in runner.copies], "staged": runner.staged, "kargs": runner.kargs,
            "layered": list(runner.layered), "flatpaks": sorted(runner.flatpaks)}


def removals(runner):
    return [argv for argv in runner.mutating_calls() if argv[0] == "rm" or argv[:3] == ["btrfs", "subvolume", "delete"]]


def finished(world):
    return os.path.exists(world.path(PROGRESS + "/outcome.json"))


def go(world, runner, answers=None, until=None, limit=12, copy_asked=False, **kw):
    """Run `restore system` again and again until the outcome of phase C is written, each run after the first on a
    new boot (a reboot and a power cut both give one). `answers`: the lines of the first run, as `world.restore` takes
    them (every run after it, and the lines it does not use, say yes); `copy_asked`: the question of A0 is one of
    the lines too, and not answered by the double; `kw`: what `world.restore` takes besides (`identity=None` asks
    it); `until`: stop after this many runs. Returns [(code, asked)] of the runs; a power cut is the code "crash"."""
    runs = []
    for boot in range(2, 2 + limit):
        typed = None if answers is None or runs else list(answers) + ["y"] * 50
        try:
            out, asked = world.restore(runner, answers=typed, way_back=not copy_asked, **kw)
            runs.append((out.code, asked))
        except PowerCut:
            runs.append(("crash", []))
        if (runs[-1][0] == 0 and finished(world)) or (until and len(runs) >= until):
            break
        world.put(BOOT_ID, "boot-%d\n" % boot)
    return runs


def run(at=None, after=False):
    """(world, runner, codes of the runs): the k-th change over all the runs is the one that crashes."""
    world = machine()
    runner = Fresh(world, pool_mounted=True)
    runner.crash_at, runner.crash_after = at, after
    return world, runner, [code for code, _ in go(world, runner)]


ASKING = dict(copy_asked=True, identity=None)  # every question of the run is a typed line, the identity included


class Reference:
    """The uninterrupted run, once: what every sweep compares with, and the questions and calls it made."""
    world = runner = None

    @classmethod
    def get(cls, **kw):
        if cls.world is None:
            cls.world = machine()
            cls.runner = Fresh(cls.world, pool_mounted=True)
            runs = go(cls.world, cls.runner, **dict(ASKING, **kw))
            assert runs[-1][0] == 0 and finished(cls.world), [c for c, _ in runs]
            cls.counts = [len(asked) for _, asked in runs]
            cls.tree, cls.out = tree(cls.world), outside_the_tree(cls.runner)
            cls.steps = sorted(cls.world.state()["steps"])
            cls.calls = [tuple(argv) for argv, _ in cls.runner.calls]
        return cls

    @classmethod
    def release(cls):
        if cls.world is not None:
            cls.world.doCleanups()
            cls.world = None

    @classmethod
    def reached_by(cls, world, runner):
        """What differs from the reference in a world the chain ended in; empty when it is the same end."""
        found = []
        if not finished(world):
            found.append("the outcome of phase C is not written")
        if sorted(world.state()["steps"]) != cls.steps:
            found.append("the recorded steps differ")
        found += differences(cls.tree, tree(world))
        if outside_the_tree(runner) != cls.out:
            found.append("what no file shows differs: %s" % outside_the_tree(runner))
        return found
