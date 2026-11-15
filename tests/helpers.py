"""Shared test helpers: make the package in src/ importable, recorded fixtures, a fake command runner."""
import datetime
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURES = os.path.join(ROOT, "tests", "fixtures")
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from smartsnap import errors, runner  # noqa: E402


def fixture(name, binary=False):
    with open(os.path.join(FIXTURES, name), "rb" if binary else "r", **({} if binary else {"encoding": "utf-8"})) as fh:
        return fh.read()


class FakeRunner:
    """Answers commands from a list of (argv_prefix, returncode, stdout, stderr). No process is started.

    `run` has the signature of `Runner.run`; test_runner_config checks that the two stay the same.
    """

    def __init__(self, rules, dry_run=False):
        self.rules = [(tuple(p), rc, out, err) for p, rc, out, err in rules]
        self.calls = []
        self.inputs = []  # what was given on stdin, parallel to `calls` (a secret must go here, never into argv)
        self.dry_run = dry_run

    def run(self, argv, *, mutating=False, check=True, input=None, text=True, timeout=None):
        argv = list(argv)
        self.calls.append((argv, mutating))
        self.inputs.append(input)
        for prefix, rc, out, err in self.rules:
            if tuple(argv[:len(prefix)]) == prefix:
                if text and isinstance(out, bytes):
                    out = out.decode()
                if not text and isinstance(out, str):
                    out = out.encode()
                res = runner.CommandResult(argv, rc, out, err)
                if check and rc != 0:
                    # like Runner.run: the command, then the end of its stderr
                    raise errors.Failure("command failed (exit %d): %s\n%s" % (rc, " ".join(argv), runner.tail(err)))
                return res
        raise AssertionError("unexpected command: %r" % argv)


FIXED_NOW = datetime.datetime(2026, 11, 15, 10, 0, 0, tzinfo=datetime.timezone.utc)
