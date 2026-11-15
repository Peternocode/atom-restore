"""Shared test helpers: load the single-file program, recorded fixtures, a fake command runner."""
import datetime
import importlib.machinery
import importlib.util
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURES = os.path.join(ROOT, "tests", "fixtures")


def load_module():
    path = os.path.join(ROOT, "smartsnap")
    loader = importlib.machinery.SourceFileLoader("smartsnap", path)
    spec = importlib.util.spec_from_loader("smartsnap", loader)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["smartsnap"] = mod
    loader.exec_module(mod)
    return mod


ss = load_module()


def fixture(name, binary=False):
    with open(os.path.join(FIXTURES, name), "rb" if binary else "r", **({} if binary else {"encoding": "utf-8"})) as fh:
        return fh.read()


class FakeRunner:
    """Answers commands from a list of (argv_prefix, returncode, stdout, stderr). No process is started."""

    def __init__(self, rules, dry_run=False):
        self.rules = [(tuple(p), rc, out, err) for p, rc, out, err in rules]
        self.calls = []
        self.dry_run = dry_run

    def run(self, argv, *, mutating=False, check=True, input=None, text=True, timeout=None):
        argv = list(argv)
        self.calls.append((argv, mutating))
        for prefix, rc, out, err in self.rules:
            if tuple(argv[:len(prefix)]) == prefix:
                if text and isinstance(out, bytes):
                    out = out.decode()
                if not text and isinstance(out, str):
                    out = out.encode()
                res = ss.CommandResult(argv, rc, out, err)
                if check and rc != 0:
                    raise ss.Failure("command failed (exit %d): %s" % (rc, " ".join(argv)))
                return res
        raise AssertionError("unexpected command: %r" % argv)


FIXED_NOW = datetime.datetime(2026, 11, 15, 10, 0, 0, tzinfo=datetime.timezone.utc)
