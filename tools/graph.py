#!/usr/bin/env python3
"""The graph of `restore system` made from the sweeps on the doubles (spec E.20, ADR-0120 item 3). Development only, on
demand, not stored in the spec: the doubles of `tests/` run the restore, it is interrupted at every point of the three
sweeps, and each interrupted run is run again with every answer yes.

    python3 tools/graph.py json            # nodes, edges and dead ends as data (ADR-0079)
    python3 tools/graph.py mermaid         # the same as a Mermaid flowchart for the person
    python3 tools/graph.py dead-ends       # only the dead ends, one line each; exit 1 when there are any

A node is the state of a run that stopped: the steps recorded in `state.json` and the reboot that waits. An edge
leads from the node an interruption left to the node where the rerun with every answer yes ended; its kind says what
interrupted (a power cut before or after a change, a wrong answer to a question, a command that failed). A dead end is
a node from which that rerun does not reach what the uninterrupted run reaches (`Reference.reached_by`). The sweeps
are the ones of `tests/prop/` (`test_restore_rerun.py`, `test_restore_answers.py`, `test_restore_failures.py`), made
again here because a test says "passed" and this keeps each point.
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _path in (os.path.join(ROOT, "src"), os.path.join(ROOT, "tests")):
    sys.path.insert(0, _path)

from fresh_system import Fresh, PowerCut  # noqa: E402
from restore_chain import ASKING, BOOT_ID, Reference, finished, machine  # noqa: E402

WRONG = ["n", "q", "", "1", "99", "word", None]  # None: the end of input, as in the sweep of answers
LIMIT = 14  # runs of one chain; a restore takes four


def node_of(world):
    """(key, label) of what a stopped run left: the recorded steps and the reboot that waits."""
    if finished(world):
        return ("end",), "the restore is finished"
    try:
        state = world.state()
    except (OSError, ValueError):
        return ("start",), "nothing recorded"
    steps = list(state.get("steps", {}))
    waits = (state.get("reboot") or {}).get("after")
    label = "%s (%d steps)" % (steps[-1] if steps else "no step", len(steps)) + (", waits for the reboot after %s" % waits if waits else "")
    return (tuple(sorted(steps)), waits), label


class Chain:
    """One world and the runs in it, each on a boot of its own."""

    def __init__(self, ref, **runner_state):
        self.ref = ref
        self.world = machine()
        self.runner = Fresh(self.world, pool_mounted=True)
        for name, value in runner_state.items():
            setattr(self.runner, name, value)
        self.boot = 1

    def step(self, answers=None):
        """One run; its code, or "crash" for a power cut."""
        self.boot += 1
        self.world.put(BOOT_ID, "boot-%d\n" % self.boot)
        try:
            out, _ = self.world.restore(self.runner, answers=answers, way_back=False, **{"identity": None})
            return out.code
        except PowerCut:
            return "crash"

    def done(self):
        return finished(self.world)

    def finish(self):
        """Every answer yes, run after run, until the outcome is written or the limit is reached."""
        for _ in range(LIMIT):
            if self.done():
                break
            self.step()
        return self.ref.reached_by(self.world, self.runner)

    def close(self):
        self.world.doCleanups()


def sweep_crashes(ref):
    for k in range(len(ref.runner.mutating_calls())):
        for after in (False, True):
            chain = Chain(ref, crash_at=k, crash_after=after)
            try:
                for _ in range(LIMIT):
                    if chain.step() == "crash":
                        break
                    if chain.done():
                        break
                call = ref.runner.mutating_calls()[k]
                yield ("crash", "%s change %d (%s)" % ("after" if after else "before", k, " ".join(call)[:60])), chain
            finally:
                chain.close()


def sweep_answers(ref):
    counts = ref.counts
    for k in range(sum(counts)):
        run_no = next(i for i in range(len(counts)) if k < sum(counts[:i + 1]))
        pos = k - sum(counts[:run_no])
        for answer in ["y"] + WRONG:
            chain = Chain(ref)
            try:
                for _ in range(run_no):
                    chain.step()
                chain.step(answers=["y"] * pos + ([] if answer is None else [answer]))
                yield ("answer", "question %d of run %d: %s" % (pos, run_no + 1, "end of input" if answer is None else repr(answer))), chain
            finally:
                chain.close()


def sweep_failures(ref):
    first = {}
    for k, argv in enumerate(ref.calls):
        first.setdefault(argv, k)
    for argv, k in first.items():
        chain = Chain(ref, fail_at=k)
        try:
            for _ in range(LIMIT):
                code = chain.step()
                if chain.runner.fail_at is None or code == "crash" or chain.done():
                    break
            yield ("failure", "command %d fails: %s" % (k, " ".join(argv)[:60])), chain
        finally:
            chain.close()


def build():
    ref = Reference.get(**ASKING)
    nodes, edges, dead = {}, {}, {}
    points = 0
    try:
        for sweep in (sweep_crashes, sweep_answers, sweep_failures):
            for (kind, what), chain in sweep(ref):
                points += 1
                source_key, source_label = node_of(chain.world)
                left = chain.finish()
                target_key, target_label = node_of(chain.world)
                for key, label in ((source_key, source_label), (target_key, target_label)):
                    nodes.setdefault(key, label)
                edge = edges.setdefault((source_key, target_key, kind), {"count": 0, "examples": []})
                edge["count"] += 1
                if len(edge["examples"]) < 3:
                    edge["examples"].append(what)
                if left:
                    dead.setdefault(source_key, []).append({"cause": "%s: %s" % (kind, what), "left": left[:3]})
    finally:
        Reference.release()
    ids = {key: "n%d" % i for i, key in enumerate(sorted(nodes, key=lambda k: (len(k[0]) if isinstance(k[0], tuple) else 0, str(k))))}
    return {"points": points,
            "nodes": {ids[k]: {"label": nodes[k], "dead_end": k in dead} for k in nodes},
            "edges": [{"from": ids[a], "to": ids[b], "kind": kind, **info} for (a, b, kind), info in edges.items()],
            "dead_ends": [{"node": ids[k], "label": nodes[k], "reruns": v} for k, v in dead.items()]}


def mermaid(graph):
    lines = ["flowchart TD"]
    for ident, node in sorted(graph["nodes"].items()):
        lines.append('  %s["%s"]%s' % (ident, node["label"].replace('"', "'"), ":::dead" if node["dead_end"] else ""))
    for edge in sorted(graph["edges"], key=lambda e: (e["from"], e["to"], e["kind"])):
        lines.append('  %s -->|"%s x%d, then every answer yes"| %s' % (edge["from"], edge["kind"], edge["count"], edge["to"]))
    lines.append("  classDef dead fill:#fdd,stroke:#a00")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("what", choices=["json", "mermaid", "dead-ends"])
    args = parser.parse_args(argv)
    graph = build()
    if args.what == "json":
        print(json.dumps(graph, indent=2, sort_keys=True))
    elif args.what == "mermaid":
        print(mermaid(graph))
    else:
        for dead in graph["dead_ends"]:
            print("%s: %d interruptions do not reach the end; first: %s" % (dead["label"], len(dead["reruns"]), dead["reruns"][0]["cause"]))
        print("%d points swept, %d dead ends" % (graph["points"], len(graph["dead_ends"])))
        return 1 if graph["dead_ends"] else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
