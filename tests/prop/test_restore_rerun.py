"""T-resume on the doubles (7.2, D7, ADR-0014, ADR-0120): `restore system` interrupted at any of its changes, before
or after the change is made, and run again, through the reboots to the end of phase C, reaches what an uninterrupted
run reaches, and neither run removes anything that the uninterrupted run does not. A crash between two writes of
Python itself (not a command) is not modelled here."""
import unittest

try:
    from hypothesis import given, strategies as st
except ImportError:
    raise unittest.SkipTest("Hypothesis is not installed (the virtual environment of development, 4.3)")

import helpers
from restore_chain import differences, finished, outside_the_tree, removals, run, tree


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
            self.assertEqual(differences(ref.tree, tree(world)), [],
                             "the rerun differs from an uninterrupted run (crash at change %d)" % at)
            self.assertEqual([r for r in removals(runner) if r not in removals(ref.runner)], [])
            self.assertEqual(outside_the_tree(runner), outside_the_tree(ref.runner),
                             "the rerun left something more or less outside the files (crash at change %d)" % at)
        finally:
            world.doCleanups()
