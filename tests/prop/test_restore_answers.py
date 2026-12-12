"""The sweep of answers on the doubles (ADR-0120, item 1): each question of the restore, with each kind of wrong answer
(a no, a q, an empty line, a number in range and one out of range, a word, the end of input), then the restore run again
with every answer yes, through the reboots; and a run in which no question is answered yes changes nothing (7.2, 8)."""
import helpers
from fresh_system import Fresh
from restore_chain import ASKING, BOOT_ID, Reference, go, machine, tree

ALPHABET = ["n", "q", "", "1", "99", "word", None]  # None: the end of input
EVERY = ["y"] + ALPHABET


class Answers(helpers.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ref = Reference.get()

    @classmethod
    def tearDownClass(cls):
        Reference.release()

    def test_a_wrong_answer_at_any_question_does_not_end_in_a_dead_end(self):
        counts = self.ref.counts
        for k in range(sum(counts)):
            run_no = next(i for i in range(len(counts)) if k < sum(counts[:i + 1]))
            pos = k - sum(counts[:run_no])
            for answer in EVERY:
                with self.subTest(question=k, answer=answer):
                    world = machine()
                    self.addCleanup(world.doCleanups)
                    runner = Fresh(world, pool_mounted=True)
                    if run_no:
                        go(world, runner, until=run_no, **ASKING)
                    typed = ["y"] * pos + ([] if answer is None else [answer])
                    world.restore(runner, answers=typed, way_back=False, identity=None)  # no exception escapes
                    world.put(BOOT_ID, "boot-%d\n" % (50 + k))
                    go(world, runner, **ASKING)  # every answer yes
                    self.assertEqual(self.ref.reached_by(world, runner), [])

    def test_a_run_in_which_nothing_is_answered_yes_changes_nothing(self):
        for answer in ALPHABET:
            with self.subTest(answer=answer):
                world = machine()
                self.addCleanup(world.doCleanups)
                runner = Fresh(world, pool_mounted=True)
                before = tree(world)
                out, _ = world.restore(runner, answers=[] if answer is None else [answer] * 20, way_back=False,
                                       identity=None)
                self.assertNotEqual(out.code, 0)
                self.assertEqual(runner.mutating_calls(), [])
                self.assertEqual(tree(world), before)
