"""progress.py: the state of `restore system` on the pool and the plan-confirm-apply-verify cycle (spec 7.2, E.21)."""
import json
import os
import stat

import helpers
from smartsnap import errors, progress

POOL = helpers.POOL


class Recorder:
    """Steps whose effect is a set of names in `effects`, so that apply and verify can be watched."""

    def __init__(self):
        self.effects, self.applied = set(), []

    def step(self, name, lines=("do it",), works=True):
        def apply():
            self.applied.append(name)
            if works:
                self.effects.add(name)
            return {"what": name}
        return progress.Step(name, lambda: list(lines), apply, lambda: name in self.effects)


class StateTests(helpers.World):
    def test_start_writes_a_private_state_and_load_reads_it(self):
        ctx = self.make_ctx(helpers.FakeRunner([]))
        p = progress.Progress(ctx, POOL)
        self.assertIsNone(p.load())
        p.start({"home": "home.20261120T1200"}, "2026-11-20T12:00:00Z")
        p.record("A5", kargs=["quiet"])
        directory = self.path(POOL + "/.smartsnap-restore")
        self.assertEqual(stat.S_IMODE(os.stat(directory).st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(os.stat(directory + "/state.json").st_mode), 0o600)
        again = progress.Progress(ctx, POOL)
        state = again.load()
        self.assertEqual(state["backup"], {"home": "home.20261120T1200"})
        self.assertTrue(again.done("A5"))
        self.assertEqual(again.data("A5")["kargs"], ["quiet"])
        self.assertEqual(again.data("A5")["done"], "2026-11-15T10:00:00Z")

    def test_a_damaged_state_is_not_replaced(self):
        self.put(POOL + "/.smartsnap-restore/state.json", "{not json")
        with self.assertRaises(errors.Failure) as cm:
            progress.Progress(self.make_ctx(helpers.FakeRunner([])), POOL).load()
        self.assertIn("move it away to start over", str(cm.exception))
        self.assertEqual(self.read(POOL + "/.smartsnap-restore/state.json"), "{not json")

    def test_a_dry_run_writes_nothing(self):
        p = progress.Progress(self.make_ctx(helpers.FakeRunner([], dry_run=True)), POOL)
        p.start({}, "t")
        p.record("A3")
        self.assertFalse(self.exists(POOL + "/.smartsnap-restore"))


class RunPhaseTests(helpers.World):
    def setUp(self):
        super().setUp()
        self.ctx = self.make_ctx(helpers.FakeRunner([]))
        self.p = progress.Progress(self.ctx, POOL)
        self.p.start({}, "t")
        self.r = Recorder()

    def run_phase(self, steps, answer=True, ctx=None):
        return helpers.call(progress.run_phase, ctx or self.ctx, self.p, "Phase X", steps, lambda q: answer)

    def recorded(self):
        return json.loads(self.read(POOL + "/.smartsnap-restore/state.json"))["steps"]

    def test_plans_are_shown_then_each_step_is_applied_verified_and_recorded(self):
        out = self.run_phase([self.r.step("X1", ("first", "detail")), self.r.step("X2", ("second",))])
        self.assertIs(out.code, True)
        self.assertEqual(out.out, "Phase X:\n  X1  first\n        detail\n  X2  second\n")
        self.assertEqual(self.r.applied, ["X1", "X2"])
        self.assertEqual(self.recorded()["X1"]["what"], "X1")

    def test_a_step_with_nothing_to_do_is_recorded_without_asking(self):
        asked = []
        out = helpers.call(progress.run_phase, self.ctx, self.p, "Phase X", [self.r.step("X1", ())],
                           lambda q: asked.append(q))
        self.assertIs(out.code, False)
        self.assertEqual((asked, out.out), ([], ""))
        self.assertEqual(self.recorded()["X1"]["skipped"], "nothing to do")

    def test_declined_changes_nothing(self):
        out = self.run_phase([self.r.step("X1")], answer=False)
        self.assertIsInstance(out.code, errors.Declined)
        self.assertEqual(self.r.applied, [])
        self.assertNotIn("X1", self.recorded())

    def test_a_step_whose_result_is_there_is_recorded_without_applying(self):
        self.r.effects.add("X1")  # an earlier run applied it and stopped before recording
        self.run_phase([self.r.step("X1"), self.r.step("X2")])
        self.assertEqual(self.r.applied, ["X2"])
        self.assertEqual(self.recorded()["X1"]["found"], "already in place")

    def test_a_failed_verification_stops_and_is_not_recorded(self):
        out = self.run_phase([self.r.step("X1"), self.r.step("X2", works=False), self.r.step("X3")])
        self.assertIsInstance(out.code, errors.VerificationError)
        self.assertIn("step X2 did not have its effect", str(out.code))
        self.assertEqual(self.r.applied, ["X1", "X2"])
        self.assertEqual(sorted(self.recorded()), ["X1"])

    def test_recorded_steps_are_skipped(self):
        self.p.record("X1")
        self.run_phase([self.r.step("X1"), self.r.step("X2")])
        self.assertEqual(self.r.applied, ["X2"])

    def test_a_dry_run_prints_the_plans_and_applies_nothing(self):
        ctx = self.make_ctx(helpers.FakeRunner([], dry_run=True))
        p = progress.Progress(ctx, POOL)
        p.start({}, "t")
        out = helpers.call(progress.run_phase, ctx, p, "Phase X", [self.r.step("X1")], lambda q: True)
        self.assertIs(out.code, False)
        self.assertIn("X1  do it", out.out)
        self.assertIn("dry run: nothing changed", out.out)
        self.assertEqual(self.r.applied, [])
