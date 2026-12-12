#!/usr/bin/env python3
"""What the doubles cannot show (ADR-0125; development only, standard library only).

    tools/gaps.py report    the rows of the table in E.20, each with its VM test or `none yet`
    tools/gaps.py check     the named VM tests that do not exist; exit 1 when there is one
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import decisions  # noqa: E402

NOTE = os.path.join(decisions.ROOT, "spec", "notes", "e20-vm-scenarios.md")
SECTION = re.compile(r"^#### What the doubles cannot show.*?\n(.*?)(?=^#{1,4} |\Z)", re.M | re.S)
NONE_YET = "none yet"


def rows(text):
    """[(gap, what, covered, changed)] of the table of the section; covered is a reference or `none yet`."""
    section = SECTION.search(text)
    found = []
    for line in (section.group(1) if section else "").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")] if line.startswith("|") else []
        if len(cells) == 4 and cells[0] != "Gap" and not set(cells[0]) <= {"-", ":"}:
            found.append(tuple(cells))
    return found


def missing(found):
    """The rows whose VM test is not there: [(gap, what the cell says)]."""
    bad = []
    for gap, _, covered, _ in found:
        if covered == NONE_YET:
            continue
        refs = decisions.TEST_REF.findall(covered)
        if not refs or not all(decisions.test_exists(*ref) for ref in refs):
            bad.append((gap, covered))
    return bad


def summary(found):
    open_ = [gap for gap, _, covered, _ in found if covered == NONE_YET]
    return "%d rows, %d with no VM test yet" % (len(found), len(open_))


def read():
    with open(NOTE, encoding="utf-8") as fh:
        return rows(fh.read())


def main(argv):
    if argv not in (["report"], ["check"]):
        print(__doc__, file=sys.stderr)
        return 2
    found = read()
    if argv == ["report"]:
        print("what the doubles cannot show (E.20): " + summary(found))
        for gap, _, covered, _ in found:
            print("  %s: %s" % (gap, covered))
        return 0
    bad = missing(found)
    for gap, covered in bad:
        print("E.20, the doubles' gaps: %s names %s, which is not there" % (gap, covered), file=sys.stderr)
    return 1 if bad or not found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
