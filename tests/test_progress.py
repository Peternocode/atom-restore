"""progress.py: the state of `restore system` on the pool and the plan-confirm-apply-verify cycle (spec 7.2, E.21)."""
import json
import os
import stat

import helpers
from smartsnap import config, errors, progress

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


class Subvolumes(helpers.FakeRunner):
    """Subvolumes by path with an id, on the world's tree: `btrfs subvolume show` reports the id, `mv -T` and
    `mv -T --exchange` rename the directories and the ids with them."""

    def __init__(self, world, ids, exchange=True, fail=None):
        super().__init__([(["sync"], 0, "", "")])
        self.world, self.ids, self.exchange, self.fail = world, dict(ids), exchange, fail
        for p in ids:
            world.mkdir(p)

    def _spawn(self, argv, *, input, text, timeout):
        w = self.world
        if self.fail and argv == self.fail:
            return 1, "", "injected failure"
        if argv[:3] == ["btrfs", "subvolume", "show"]:
            i = self.ids.get(argv[3])
            return (0, "%s\n\tSubvolume ID: \t\t%d\n" % (argv[3], i), "") if i else (1, "", "Not a Btrfs subvolume")
        if argv[:2] == ["mv", "--help"]:
            return 0, "  -T\n" + ("      --exchange  swap\n" if self.exchange else ""), ""
        if argv[:3] == ["mv", "-T", "--exchange"]:
            a, b = argv[3:5]
            os.rename(w.path(a), w.path(a) + ".x")
            os.rename(w.path(b), w.path(a))
            os.rename(w.path(a) + ".x", w.path(b))
            self.ids[a], self.ids[b] = self.ids[b], self.ids[a]
            return 0, "", ""
        if argv[:2] == ["mv", "-T"]:
            os.rename(w.path(argv[2]), w.path(argv[3]))
            self.ids[argv[3]] = self.ids.pop(argv[2])
            return 0, "", ""
        return super()._spawn(argv, input=input, text=text, timeout=timeout)


class ExchangeStepTests(helpers.World):
    """Spec 7.4 (B5) and 7.5: the restored copy takes the live name, the old one is kept under a new name (D7)."""
    LIVE, RESTORED = POOL + "/var", POOL + "/var.restored"
    ASIDE = POOL + "/var.before-restore.20261115T100000"

    def ctx(self, runner):
        return self.make_ctx(runner, config.Config(pool=POOL))

    def step(self, runner):
        ctx = self.ctx(runner)
        p = progress.Progress(ctx, POOL)
        p.start({}, "t")
        return p, progress.exchange_step(ctx, p, "B7", "var")

    def test_the_restored_var_takes_the_name_and_the_old_one_is_kept(self):
        runner = Subvolumes(self, {self.LIVE: 258, self.RESTORED: 301})
        self.put(self.LIVE + "/old", "fresh")
        p, step = self.step(runner)
        self.assertEqual(step.name, "B7")
        self.assertIn("exchange %s and %s" % (self.RESTORED, self.LIVE), step.plan()[0])
        self.assertFalse(step.verify())
        step.apply()
        self.assertTrue(step.verify())
        self.assertEqual(runner.ids, {self.LIVE: 301, self.ASIDE: 258})
        self.assertEqual(self.read(self.ASIDE + "/old"), "fresh")
        self.assertEqual(p.state["exchange_var"], {"old": 258, "new": 301, "aside": self.ASIDE})
        self.assertNotIn("exchange_home", p.state)

    def test_a_rerun_after_the_exchange_only_renames(self):
        crash = Subvolumes(self, {self.LIVE: 258, self.RESTORED: 301}, fail=["mv", "-T", self.RESTORED, self.ASIDE])
        p, step = self.step(crash)
        with self.assertRaises(errors.Failure):
            step.apply()
        again = Subvolumes(self, {})
        again.ids = crash.ids
        resumed = progress.Progress(self.ctx(again), POOL)
        resumed.load()
        step = progress.exchange_step(resumed.ctx, resumed, "B7", "var")
        step.apply()
        self.assertTrue(step.verify())
        self.assertNotIn(["mv", "-T", "--exchange", self.RESTORED, self.LIVE], again.mutating_calls())
        self.assertEqual(again.ids, {self.LIVE: 301, self.ASIDE: 258})

    def test_without_exchange_two_renames_give_the_same_result(self):
        runner = Subvolumes(self, {self.LIVE: 258, self.RESTORED: 301}, exchange=False)
        _, step = self.step(runner)
        step.apply()
        self.assertTrue(step.verify())
        self.assertIn(["mv", "-T", self.LIVE, self.ASIDE], runner.mutating_calls())
        self.assertEqual(runner.ids, {self.LIVE: 301, self.ASIDE: 258})
