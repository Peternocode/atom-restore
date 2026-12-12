#!/usr/bin/env python3
"""The order of work, derived from the links in the plan (spec 10.1, ADR-0099; development only, standard library only).

    tools/plan.py report    what is ready, limited and blocked, each with what holds it
    tools/plan.py brief     one line each, by label (the hook SessionStart runs it)
    tools/plan.py check     the errors of form; exit 1 when there is one

A comment `<!-- work {JSON} -->` per open item of `spec/10-plan.md` gives its links, one comment
`<!-- closed [labels] -->` the milestones that are done.
"""
import graphlib
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gaps  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLAN = os.path.join(ROOT, "spec", "10-plan.md")
WORK = re.compile(r"^<!-- work (.*) -->$", re.M)
CLOSED = re.compile(r"^<!-- closed (.*) -->$", re.M)
MILESTONE = re.compile(r"^\| (M[\d.]+) \|", re.M)
LABEL = re.compile(r"M\d+(\.\w+)*")
LINKS = ("after", "waits", "limited-by")
LIMIT = ("on", "may", "may-not", "lifted-when")


def parse(text):
    """(items by label, closed labels, errors of form)."""
    items, closed, errors = {}, [], []
    for raw in CLOSED.findall(text):
        try:
            closed.extend(json.loads(raw))
        except (ValueError, TypeError):
            errors.append("not a JSON list: closed %s" % raw)
    for raw in WORK.findall(text):
        try:
            item = json.loads(raw)
            label = item["id"]
        except (ValueError, KeyError, TypeError):
            errors.append("not a JSON object with an id: work %s" % raw)
            continue
        if label in items or label in closed:
            errors.append("%s: written twice, or both open and closed" % label)
        items[label] = item
    return items, closed, errors


def check(text):
    """Every error of form; what is forgotten or wrong in the links themselves no check sees (ADR-0099)."""
    items, closed, errors = parse(text)
    known = set(items) | set(closed)
    errors += ["%s: a milestone of the table that is neither open nor closed" % m
               for m in MILESTONE.findall(text) if m not in known]
    for label, item in items.items():
        errors += ["%s: unknown field %r" % (label, k) for k in item if k != "id" and k not in LINKS]
        if not any(k in item for k in LINKS):
            errors.append("%s: no link (after, waits or limited-by)" % label)
        errors += ["%s: after %s, which is not in the plan" % (label, a) for a in item.get("after", []) if a not in known]
        limit = item.get("limited-by")
        if limit is None:
            continue
        errors += ["%s: limited-by has no %r" % (label, k) for k in LIMIT if not limit.get(k)]
        on = limit.get("on") or ""
        if LABEL.fullmatch(on) and on not in items:
            errors.append("%s: limited by %s, which is closed or not in the plan" % (label, on))
    try:
        tuple(graphlib.TopologicalSorter({k: [a for a in v.get("after", []) if a in items]
                                          for k, v in items.items()}).static_order())
    except graphlib.CycleError as exc:
        errors.append("a cycle: %s" % " after ".join(reversed(exc.args[1])))
    return errors


def groups(items):
    """{"ready": [...], "limited": [...], "blocked": [(label, [reasons])]}, in the order of the plan."""
    out = {"ready": [], "limited": [], "blocked": []}
    for label, item in items.items():
        reasons = ["after %s" % a for a in item.get("after", []) if a in items]
        reasons += ["waits: %s" % w for w in item.get("waits", [])]
        if reasons:
            out["blocked"].append((label, reasons))
        elif "limited-by" in item:
            out["limited"].append(label)
        else:
            out["ready"].append(label)
    return out


def report(items):
    found = groups(items)
    lines = ["ready: %s" % (" ".join(found["ready"]) or "none"), "limited:"]
    for label in found["limited"]:
        limit = items[label]["limited-by"]
        lines.append("  %s by %s\n      may: %s\n      may not: %s\n      lifted when: %s"
                     % ((label,) + tuple(limit[k] for k in LIMIT)))
    lines.append("blocked:")
    lines += ["  %s  %s" % (label, "; ".join(reasons)) for label, reasons in found["blocked"]]
    lines.append("doubles cannot show (E.20, ADR-0125): " + gaps.summary(gaps.read()))
    return lines


def brief(items):
    found = groups(items)
    return ["work (tools/plan.py report): ready %s; limited %s; blocked %s"
            % (" ".join(found["ready"]) or "none", " ".join(found["limited"]) or "none",
               " ".join(label for label, _ in found["blocked"]) or "none"),
            "doubles cannot show (E.20): " + gaps.summary(gaps.read())]


def main(argv):
    if argv not in (["report"], ["brief"], ["check"]):
        print(__doc__, file=sys.stderr)
        return 2
    with open(PLAN, encoding="utf-8") as fh:
        text = fh.read()
    errors = check(text)
    if errors:
        print("\n".join("plan: " + e for e in errors))
        return 1
    if argv != ["check"]:
        print("\n".join({"report": report, "brief": brief}[argv[0]](parse(text)[0])))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
