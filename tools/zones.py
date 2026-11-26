#!/usr/bin/env python3
"""The test files by zone (spec 4.3, E.15; ADR-0032, ADR-0033). Development only, standard library only.

    tools/zones.py          the number of tests of each zone, by level (what the hook prints after the tests pass)

The zone of a test file comes from a rule: `tests/test_<x>.py` and `tests/prop/test_<x>.py` belong to the program when
`<x>` is a module of `src/smartsnap`, to development when it is a tool of `tools/`; `vmtests/test_*.py` test the
delivered program on a VM. The files the rule cannot place are a table of E.15, read here; `tests/test_zones.py`
fails on a file that is placed by neither, by both, or listed without existing.
"""
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ZONES = ("program", "development", "disk formats")
LEVELS = (("unit", "tests", "test_*.py"), ("property", os.path.join("tests", "prop"), "test_*.py"),
          ("VM", "vmtests", "test_*.py"))


def test_files():
    """{relative path: level} of every test file."""
    found = {}
    for level, directory, _ in LEVELS:
        full = os.path.join(ROOT, directory)
        for name in sorted(os.listdir(full)) if os.path.isdir(full) else []:
            if re.fullmatch(r"test_\w+\.py", name):
                found[os.path.join(directory, name)] = level
    return found


def by_rule(path):
    """The zone the rule gives the file, or None."""
    directory, name = os.path.split(path)
    if directory == "vmtests":
        return "program"
    stem = name[len("test_"):-len(".py")]
    if os.path.isfile(os.path.join(ROOT, "src", "smartsnap", stem + ".py")):
        return "program"
    if any(os.path.isfile(os.path.join(ROOT, "tools", stem + ext)) for ext in (".py", ".sh")):
        return "development"
    return None


def listed():
    """{path: zone} of the table of E.15, the files the rule cannot place."""
    with open(os.path.join(ROOT, "spec", "notes", "e15-test-layout.md"), encoding="utf-8") as fh:
        text = fh.read()
    section = text[text.index("**Test files by zone**"):]
    return dict(re.findall(r"^\| `((?:tests|vmtests)/[\w/]+\.py)` \| (%s) \|" % "|".join(ZONES), section, re.M))


def zone_of(path, table=None):
    table = listed() if table is None else table
    return table.get(path) or by_rule(path)


def count(path):
    """The number of tests in one file, loaded and not run; a module skipped at import counts 0."""
    directory, name = os.path.split(path)
    top = os.path.join(ROOT, "tests")
    for p in (os.path.join(ROOT, directory), top, os.path.join(ROOT, "tools")):
        if p not in sys.path:
            sys.path.insert(0, p)
    suite = unittest.TestLoader().discover(os.path.join(ROOT, directory), pattern=name,
                                           top_level_dir=top if directory.startswith("tests") else None)

    def walk(s):
        for t in s:
            if isinstance(t, unittest.TestSuite):
                yield from walk(t)
            elif type(t).__name__ not in ("ModuleSkipped", "_FailedTest"):  # a module that raised SkipTest
                yield t
    return sum(1 for _ in walk(suite))


def counts():
    """{(zone, level): number of tests}."""
    table, found = listed(), {}
    for path, level in test_files().items():
        key = (zone_of(path, table) or "no zone", level)
        found[key] = found.get(key, 0) + count(path)
    return found


def main():
    sys.dont_write_bytecode = True
    found = counts()
    for zone in ZONES + ("no zone",):
        row = ["%s %d" % (level, found[(zone, level)]) for level, _, _ in LEVELS if found.get((zone, level))]
        if row:
            print("  %-13s %s" % (zone, ", ".join(row)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
