"""tools/graph.py (ADR-0120 item 3): the node a stopped run leaves, and the Mermaid text. The sweeps themselves are run
by the tool (16 s) and, as tests, by `tests/prop/`."""
import os
import sys

import helpers

sys.path.insert(0, os.path.join(helpers.ROOT, "tools"))
import graph  # noqa: E402


class FakeWorld:
    def __init__(self, steps, waits=None, is_finished=False):
        self.steps, self.waits, self.is_finished = steps, waits, is_finished

    def state(self):
        return {"steps": {s: {} for s in self.steps}, "reboot": {"after": self.waits} if self.waits else None}


class NodeTests(helpers.TestCase):
    def test_a_node_is_the_recorded_steps_and_the_reboot_that_waits(self):
        graph.finished = lambda world: world.is_finished  # the tool reads the outcome file of the double
        self.addCleanup(lambda: setattr(graph, "finished", graph_finished))
        key, label = graph.node_of(FakeWorld(["A0", "A5"], waits="A"))
        self.assertEqual(key, (("A0", "A5"), "A"))
        self.assertEqual(label, "A5 (2 steps), waits for the reboot after A")
        self.assertEqual(graph.node_of(FakeWorld([], is_finished=True)), (("end",), "the restore is finished"))

    def test_nothing_recorded_is_the_start(self):
        class Empty(FakeWorld):
            def state(self):
                raise OSError("no state.json")
        graph.finished = lambda world: False
        self.addCleanup(lambda: setattr(graph, "finished", graph_finished))
        self.assertEqual(graph.node_of(Empty([])), (("start",), "nothing recorded"))


graph_finished = graph.finished


class MermaidTests(helpers.TestCase):
    def test_the_nodes_the_edges_and_the_dead_ends_are_drawn(self):
        data = {"nodes": {"n0": {"label": "done", "dead_end": False}, "n1": {"label": 'stuck "here"', "dead_end": True}},
                "edges": [{"from": "n1", "to": "n0", "kind": "crash", "count": 2, "examples": []}]}
        self.assertEqual(graph.mermaid(data).splitlines(), [
            "flowchart TD",
            '  n0["done"]',
            "  n1[\"stuck 'here'\"]:::dead",
            '  n1 -->|"crash x2, then every answer yes"| n0',
            "  classDef dead fill:#fdd,stroke:#a00"])
