#!/usr/bin/env python3
"""The decision log of the spec (`spec/adr/`, index `spec/DECISIONS.md`; ADR-0001 says why and how). Development
only, standard library only: nothing here is needed to build or run atom-restore.

    tools/decisions.py report               the `proposed` records with how long since each was touched and when
                                            to revisit it, the experiments running (ADR-0044), and the accepted
                                            decisions that no test holds yet
    tools/decisions.py brief                one line each: the open questions of section 11 and the records still
                                            `proposed`, by number; the hook SessionStart of `.claude/settings.json`
                                            runs it, so a session knows what is open (ADR-0082)
    tools/decisions.py check-message FILE   the commit-msg hook: warns (never refuses) when the staged change
                                            touches a decision of the spec and the message has no `Decision:`

The guard `tests/test_decisions.py` reads the records with the functions below.
"""
import ast
import json
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADR_DIR = os.path.join(ROOT, "spec", "adr")
QUESTIONS = os.path.join(ROOT, "spec", "data", "questions.json")
INDEX = os.path.join(ROOT, "spec", "DECISIONS.md")

FILENAME = re.compile(r"^(\d{4})-[a-z0-9]+(?:-[a-z0-9]+)*\.md$")
REF = re.compile(r"\bADR-(\d{4})\b")
TYPES = {"decision", "finding", "fix", "experiment"}  # experiment: ADR-0044
STATUSES = {"proposed", "accepted", "rejected", "deprecated", "superseded"}
REQUIRED = ("id", "type", "status", "decision-makers", "tags")
# Each link and the field that must answer it in the record it names.
LINKS = {"superseded_by": "supersedes", "supersedes": "superseded_by", "amends": "amended_by", "amended_by": "amends"}
# A test named by a Confirmation: `tests/test_x.py`, `tests/test_x.py::Name` or `tests/test_x.py::Class.method`.
TEST_REF = re.compile(r"`((?:tests|vmtests)/[\w/]+\.py)(?:::([\w.]+))?`")
UNCHECKED = ("Pending:", "No check:")
# The section a record names its prior art in (ADR-0067); one added after the record was accepted says so in its
# heading and may change later (ADR-0077).
PRIOR_ART_LATER = "## Prior art (found after the decision)"


def parse_value(raw):
    raw = raw.strip()
    if raw.startswith("[") and raw.endswith("]"):
        return [item.strip() for item in raw[1:-1].split(",") if item.strip()]
    return raw


def as_list(value):
    return value if isinstance(value, list) else [value] if value else []


def parse_record(name, text):
    """(front matter, title, body) of one record; the front matter is the `key: value` subset used here."""
    match = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
    if not match:
        raise ValueError("%s: no front matter between '---' lines at the top" % name)
    meta = {}
    for line in match.group(1).splitlines():
        key, sep, value = line.partition(":")
        if not sep:
            raise ValueError("%s: front matter line is not 'key: value': %r" % (name, line))
        meta[key.strip()] = parse_value(value)
    body = match.group(2)
    heading = re.search(r"^# (ADR-\d{4}): (.+)$", body, re.M)
    if not heading:
        raise ValueError("%s: no '# ADR-NNNN: title' heading" % name)
    if heading.group(1) != meta.get("id"):
        raise ValueError("%s: heading says %s, front matter id is %s" % (name, heading.group(1), meta.get("id")))
    return meta, heading.group(2).strip(), body


# What may change in a record after it is accepted (ADR-0055): its status, its links, when to revisit it, and how it is
# checked (the section Confirmation), and the prior art found after it (ADR-0077). Everything else stays as it was in
# the first commit where it was accepted.
MUTABLE_FIELDS = ("status", "superseded_by", "amended_by", "revisit-when")
# Accepted records whose fixed part was changed later, each with the user's word for it: {id: reason}.
CORRECTIONS = {}


def fixed_part(text):
    """The text of a record without what may change after it is accepted (MUTABLE_FIELDS, the Confirmation, the prior
    art found after the decision)."""
    head, sep, body = text.partition("\n---\n")
    lines = [ln for ln in head.splitlines() if ln.partition(":")[0].strip() not in MUTABLE_FIELDS]
    body = re.sub(r"^### Confirmation\n.*?(?=^## |\Z)", "", body, flags=re.S | re.M)
    body = re.sub(r"^%s\n.*?(?=^## |\Z)" % re.escape(PRIOR_ART_LATER), "", body, flags=re.S | re.M)
    return "\n".join(lines) + sep + body


def first_accepted(name):
    """The text of the record in the first commit where its status is `accepted`, or None (never committed so)."""
    path = os.path.join("spec", "adr", name)
    commits = subprocess.run(["git", "-C", ROOT, "log", "--reverse", "--format=%H", "--", path],
                             capture_output=True, text=True, check=False).stdout.split()
    for commit in commits:
        text = subprocess.run(["git", "-C", ROOT, "show", "%s:%s" % (commit, path)],
                              capture_output=True, text=True, check=False).stdout
        if re.search(r"^status: accepted$", text, re.M):
            return text
    return None


def record_files():
    return sorted(f for f in os.listdir(ADR_DIR) if f.endswith(".md"))


def read_records():
    """{file name: (front matter, title, body)} of every record."""
    found = {}
    for name in record_files():
        with open(os.path.join(ADR_DIR, name), encoding="utf-8") as fh:
            found[name] = parse_record(name, fh.read())
    return found


def confirmation(body):
    """The text of the `### Confirmation` section, or None."""
    m = re.search(r"^### Confirmation\n(.*?)(?=^#{1,3} |\Z)", body, re.M | re.S)
    return m.group(1).strip() if m else None


def needs_prior_art(meta):
    """ADR-0067, ADR-0077: every record of type decision that is not rejected."""
    return meta.get("type") == "decision" and meta.get("status") != "rejected"


def prior_art(body):
    """The text of the `## Prior art` section (written with the decision or found after it), or None."""
    m = re.search(r"^## Prior art(?: \(found after the decision\))?\n(.*?)(?=^## |\Z)", body, re.M | re.S)
    return m.group(1).strip() if m else None


def unchecked(text):
    """True when a Confirmation says the decision is not held by a test (yet)."""
    return text.startswith(UNCHECKED)


def test_exists(path, name):
    """True when the file exists and, if a name is given, defines it (`Class` or `Class.method` or a function)."""
    full = os.path.join(ROOT, path)
    if not os.path.isfile(full):
        return False
    if not name:
        return True
    with open(full, encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    scope = tree.body
    for part in name.split("."):
        node = next((n for n in scope if isinstance(n, (ast.ClassDef, ast.FunctionDef)) and n.name == part), None)
        if node is None:
            return False
        scope = node.body
    return True


# --- the commit-msg warning --------------------------------------------------------------------------------------

# A changed line of the spec that states or changes a decision: a row of the decisions D or the questions Q, a row
# of the step 0 of a milestone (`| 12 | ... |`), a row of Appendix B, or a sentence with "decided".
# The rules kept as data (ADR-0084): every changed line of these files changes a rule. The other files of spec/data/
# record what is open or where a thing comes from.
RULE_DATA = ("spec/data/policies.json", "spec/data/languages.json", "spec/data/environment.json")


def data_rule_lines(diff):
    """The added or removed lines of a `git diff -U0` of the files of `RULE_DATA`."""
    return [line for line in diff.splitlines() if line.startswith(("+", "-")) and not line.startswith(("+++", "---"))]


DECISION_LINE = re.compile(r"^[+-](?:\| (?:[DQ][0-9]+|[A-Z]|[0-9]+) \||.*\b[Dd]ecided\b)")


def spec_decision_lines(diff):
    """The added or removed lines of a `git diff -U0` of the spec that touch a decision."""
    return [line for line in diff.splitlines()
            if not line.startswith(("+++", "---")) and DECISION_LINE.match(line)]


def has_decision_trailer(message):
    return re.search(r"^Decision: ADR-\d{4}$", message, re.M) is not None


def check_message(path):
    with open(path, encoding="utf-8") as fh:
        message = "\n".join(line for line in fh.read().splitlines() if not line.startswith("#"))
    diff = subprocess.run(["git", "-C", ROOT, "diff", "--cached", "-U0", "--", "spec/*.md", "spec/notes/*.md"],
                          capture_output=True, text=True, check=False).stdout
    data = subprocess.run(["git", "-C", ROOT, "diff", "--cached", "-U0", "--"] + list(RULE_DATA),
                          capture_output=True, text=True, check=False).stdout
    lines = spec_decision_lines(diff) + data_rule_lines(data)
    if lines and not has_decision_trailer(message):
        print("commit-msg: this change touches a decision of the spec, and the message has no `Decision: ADR-NNNN`"
              " (ADR-0001). If it is a decision, add its record; if not, ignore this. First line found:\n  %s"
              % lines[0][:160], file=sys.stderr)
    return 0


# --- the report --------------------------------------------------------------------------------------------------

def last_touched(name):
    """Seconds since the record was last committed, or None when it is not committed yet."""
    out = subprocess.run(["git", "-C", ROOT, "log", "-1", "--format=%at", "--", os.path.join("spec", "adr", name)],
                         capture_output=True, text=True, check=False).stdout.strip()
    return time.time() - int(out) if out else None


def report():
    records = read_records()
    proposed = [(n, m, t) for n, (m, t, _) in records.items() if m["status"] == "proposed"]
    print("Proposed records: %d" % len(proposed))
    for name, meta, title in proposed:
        age = last_touched(name)
        print("  %s  %s  (%s)\n      revisit when: %s" % (
            meta["id"], title, "not committed" if age is None else "touched %d days ago" % (age // 86400),
            meta.get("revisit-when", "-")))
    open_checks = [(m["id"], t, confirmation(b)) for _, (m, t, b) in records.items()
                   if m["status"] == "accepted" and m["type"] == "decision" and unchecked(confirmation(b) or "")]
    running = [(m["id"], t, m.get("revisit-when", "-")) for _, (m, t, _) in records.items()
               if m["type"] == "experiment" and m["status"] == "accepted"]
    print("\nExperiments running: %d" % len(running))
    for rid, title, when in running:
        print("  %s  %s\n      revisit when: %s" % (rid, title, when))
    print("\nAccepted decisions that no test holds yet: %d" % len(open_checks))
    for rid, title, text in open_checks:
        print("  %s  %s\n      %s" % (rid, title, text.splitlines()[0][:150]))
    return 0


def brief_lines(records, questions):
    """What is open, by number only (ADR-0082): the details are a file away, and only the numbers are needed to
    know that a question is not to be decided on the way."""
    open_q = [q["id"] for q in questions if q["status"] == "open"]
    proposed = sorted(m["id"] for m, _, _ in records.values() if m["status"] == "proposed")
    return ["open questions: %s (spec/data/questions.json)" % (" ".join(open_q) or "none"),
            "proposed records: %s (tools/decisions.py report)" % (" ".join(proposed) or "none")]


def brief():
    with open(QUESTIONS, encoding="utf-8") as fh:
        questions = json.load(fh)["questions"]
    print("\n".join(brief_lines(read_records(), questions)))
    return 0


def main(argv):
    if argv[:1] == ["report"]:
        return report()
    if argv[:1] == ["brief"]:
        return brief()
    if argv[:1] == ["check-message"] and len(argv) == 2:
        return check_message(argv[1])
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
