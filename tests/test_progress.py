"""progress.py: the state of `restore system` on the pool and the plan-confirm-apply-verify cycle (spec 7.2, E.21)."""
import contextlib
import io
import json
import os
import stat
import sys

import fuzz
import helpers
from smartsnap import continuation, config, errors, progress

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
        directory = self.path(POOL + "/.atom-restore-restore")
        self.assertEqual(stat.S_IMODE(os.stat(directory).st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(os.stat(directory + "/state.json").st_mode), 0o600)
        again = progress.Progress(ctx, POOL)
        state = again.load()
        self.assertEqual(state["backup"], {"home": "home.20261120T1200"})
        self.assertTrue(again.done("A5"))
        self.assertEqual(again.data("A5")["kargs"], ["quiet"])
        self.assertEqual(again.data("A5")["done"], "2026-11-15T10:00:00Z")

    def test_a_damaged_state_is_not_replaced(self):
        self.put(POOL + "/.atom-restore-restore/state.json", "{not json")
        with self.assertRaises(errors.Failure) as cm:
            progress.Progress(self.make_ctx(helpers.FakeRunner([])), POOL).load()
        self.assertIn("move it away to start over", str(cm.exception))
        self.assertEqual(self.read(POOL + "/.atom-restore-restore/state.json"), "{not json")

    def test_a_dry_run_writes_nothing(self):
        p = progress.Progress(self.make_ctx(helpers.FakeRunner([], dry_run=True)), POOL)
        p.start({}, "t")
        p.record("A3")
        self.assertFalse(self.exists(POOL + "/.atom-restore-restore"))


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
        return json.loads(self.read(POOL + "/.atom-restore-restore/state.json"))["steps"]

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
        self.assertIs(out.code, True)  # something would be done (the caller decides whether to plan further)
        self.assertIn("X1  do it", out.out)
        self.assertIn("dry run: nothing changed", out.out)
        self.assertEqual(self.r.applied, [])


class ConfirmChoicesTests(helpers.World):
    """Section 8 for a resumable step: stored answers are applied and only `Apply?` is asked again, unless the flags
    of this run change them."""

    def ask(self, stored, preset, typed):
        ctx = self.make_ctx(helpers.FakeRunner([]))
        p = progress.Progress(ctx, POOL)
        p.start({}, "t")
        if stored:
            p.state["x_switches"] = {"a": "keep"}
        typed, asked = list(typed), []

        def line(question):
            asked.append(question)
            return typed.pop(0) if typed else None
        out = helpers.call(progress.confirm_choices, p, "x_switches", line, 1, lambda: ["  1 take  a"],
                           lambda n: None, preset, "x", "--x-take A")
        return out, asked

    def test_new_answers_are_asked_with_the_whole_template(self):
        out, asked = self.ask(stored=False, preset=False, typed=[""])
        self.assertIsNone(out.code)
        self.assertEqual(asked, ["Take these? [Y/n]"])

    def test_stored_answers_ask_only_apply(self):
        out, asked = self.ask(stored=True, preset=False, typed=["y"])
        self.assertIsNone(out.code)
        self.assertEqual(asked, ["Apply? [y/n/q]"])
        self.assertIn("(the answers of an earlier run)", out.out)

    def test_flags_of_this_run_ask_the_whole_template_again(self):
        _, asked = self.ask(stored=True, preset=True, typed=[""])
        self.assertEqual(asked, ["Take these? [Y/n]"])

    def test_stopping_names_the_flags(self):
        out, _ = self.ask(stored=False, preset=False, typed=[])
        self.assertIsInstance(out.code, errors.Declined)
        self.assertEqual(str(out.code), "nothing of x was done; the choices can also be given with --x-take A")


class ExchangeStepTests(helpers.World):
    """Spec 7.4 (B5) and 7.5: the restored copy takes the live name, the old one is kept under a new name (D7)."""
    LIVE, RESTORED = POOL + "/var", POOL + "/var.restored"
    ASIDE = POOL + "/var.before-restore.20261115T100000+0000"

    def ctx(self, runner):
        return self.make_ctx(runner, config.Config(pool=POOL))

    def subvolumes(self, **kw):
        runner = helpers.SubvolumeRunner(self, **kw)
        runner.add(self.LIVE, 258)
        runner.add(self.RESTORED, 301)
        return runner

    def ids(self, runner):
        return {p: sv["id"] for p, sv in runner.subvols.items()}

    def step(self, runner):
        ctx = self.ctx(runner)
        p = progress.Progress(ctx, POOL)
        p.start({}, "t")
        return p, progress.exchange_step(ctx, p, "B7", "var")

    def test_the_restored_var_takes_the_name_and_the_old_one_is_kept(self):
        runner = self.subvolumes()
        self.put(self.LIVE + "/old", "fresh")
        p, step = self.step(runner)
        self.assertEqual(step.name, "B7")
        self.assertIn("exchange %s and %s" % (self.RESTORED, self.LIVE), step.plan()[0])
        self.assertFalse(step.verify())
        step.apply()
        self.assertTrue(step.verify())
        self.assertEqual(self.ids(runner), {self.LIVE: 301, self.ASIDE: 258})
        self.assertEqual(self.read(self.ASIDE + "/old"), "fresh")
        self.assertEqual(p.state["exchange_var"], {"old": 258, "new": 301, "aside": self.ASIDE})
        self.assertNotIn("exchange_home", p.state)

    def test_a_rerun_after_the_exchange_only_renames(self):
        crash = self.subvolumes(fail=["mv", "-T", self.RESTORED, self.ASIDE])
        p, step = self.step(crash)
        with self.assertRaises(errors.Failure):
            step.apply()
        again = helpers.SubvolumeRunner(self)
        again.subvols = crash.subvols  # the same disk
        resumed = progress.Progress(self.ctx(again), POOL)
        resumed.load()
        step = progress.exchange_step(resumed.ctx, resumed, "B7", "var")
        step.apply()
        self.assertTrue(step.verify())
        self.assertNotIn(["mv", "-T", "--exchange", self.RESTORED, self.LIVE], again.mutating_calls())
        self.assertEqual(self.ids(again), {self.LIVE: 301, self.ASIDE: 258})

    def test_without_exchange_two_renames_give_the_same_result(self):
        runner = self.subvolumes(exchange=False)
        _, step = self.step(runner)
        step.apply()
        self.assertTrue(step.verify())
        self.assertIn(["mv", "-T", self.LIVE, self.ASIDE], runner.mutating_calls())
        self.assertEqual(self.ids(runner), {self.LIVE: 301, self.ASIDE: 258})


class _Captured:
    def __init__(self, out, err):
        self._out, self._err = out, err

    out = property(lambda self: self._out.getvalue())
    err = property(lambda self: self._err.getvalue())


@contextlib.contextmanager
def captured():
    """What is printed inside, seen as `.out` and `.err` afterwards."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        yield _Captured(out, err)


class RunLogTests(helpers.World):
    """ADR-0116: the text of a run is kept in `run.log` of the restore's directory, under a header per run."""

    def setUp(self):
        super().setUp()
        self.ctx = self.make_ctx(helpers.FakeRunner([]))
        self.directory = POOL + "/.atom-restore-restore"

    def log(self):
        return self.read(self.directory + "/run.log")

    def run_once(self, command="atom-restore restore system", before="", after=""):
        log = progress.RunLog(self.ctx)
        with captured() as out, log.recording():
            if before:
                print(before)
            p = progress.Progress(self.ctx, POOL)
            p.state["command"] = command
            progress.attach_run_log(p)
            if after:
                print(after)
        return out

    def test_what_was_printed_before_the_pool_was_known_comes_first_under_the_header(self):
        self.run_once(before="Backup: found", after="step B1")
        text = self.log()
        self.assertRegex(text, r"^\n=== \S+  atom-restore restore system ===\n\[ +0\.0\] Backup: found\n\[ +0\.0\] step B1\n$")

    def test_a_second_run_is_appended_under_its_own_header(self):
        self.run_once(after="first")
        self.run_once(command="atom-restore restore system --reboot", after="second")
        self.assertEqual(self.log().count("=== "), 2)
        self.assertLess(self.log().index("first"), self.log().index("second"))

    def test_stderr_goes_in_too_and_the_person_still_sees_everything(self):
        log = progress.RunLog(self.ctx)
        with captured() as out, log.recording():
            p = progress.Progress(self.ctx, POOL)
            progress.attach_run_log(p)
            print("to stdout")
            print("to stderr", file=sys.stderr)
        self.assertIn("to stdout", out.out)
        self.assertIn("to stderr", out.err)
        self.assertRegex(self.log(), r"\] to stdout\n\[ *[0-9.]+\] to stderr\n")

    def test_each_line_carries_the_seconds_since_the_run_started_and_notes_are_in_the_log_only(self):
        """ADR-0151: a question and what follows its answer share a line, so the answer is a line of its own."""
        clock = [100.0]
        log = progress.RunLog(self.ctx, clock=lambda: clock[0])
        with captured() as out, log.recording():
            progress.attach_run_log(progress.Progress(self.ctx, POOL))
            sys.stderr.write("Apply? [y/n] ")
            clock[0] = 190.5
            progress.noted_answers(lambda question: "y")("Apply? [y/n]")
            print("two\nlines")
        self.assertIn("[     0.0] Apply? [y/n] \n[    90.5] -- answered: 'y'\n[    90.5] two\n[    90.5] lines\n",
                      self.log())
        self.assertNotIn("answered", out.out + out.err)

    def test_the_rewritten_line_of_a_transfer_is_shown_and_not_logged(self):
        log = progress.RunLog(self.ctx)
        with captured() as out, log.recording():
            progress.attach_run_log(progress.Progress(self.ctx, POOL))
            sys.stderr.write("\r\033[K  receiving home  1.2 GiB")
            print("home received")
        self.assertIn("receiving home", out.err)
        self.assertNotIn("receiving", self.log())
        self.assertIn("home received", self.log())

    def test_a_log_that_cannot_be_written_is_said_once_and_stops_nothing(self):
        os.makedirs(self.path(self.directory + "/run.log"))  # a directory where the file should be
        out = self.run_once(after="still printed")
        self.assertEqual(out.err.count("the text of this run is no longer kept"), 1)
        self.assertIn("still printed", out.out)

    def test_a_dry_run_keeps_nothing(self):
        self.ctx = self.make_ctx(helpers.FakeRunner([], dry_run=True))
        self.run_once(after="planned")
        self.assertFalse(self.exists(self.directory))

    def test_outside_a_recording_attaching_does_nothing(self):
        progress.attach_run_log(progress.Progress(self.ctx, POOL))
        self.assertFalse(self.exists(self.directory))


class BlackBoxTests(helpers.World):
    """ADR-0117: after each step, before a reboot and at the end the run's directory is copied to the black box."""

    BOX = "/mnt/box"
    COPY = BOX + "/atom-restore-blackbox/20261212T100000Z"

    def started(self):
        self.put(self.BOX + "/keep", "x")
        runner = helpers.FakeRunner([(("sync",), 0, "", ""), (("journalctl",), 0, '{"__CURSOR": "a"}\n', "")])
        ctx = self.make_ctx(runner)
        p = progress.Progress(ctx, POOL)
        with captured() as out:
            p.start({"home": "home.20261212T1000"}, "2026-12-12T10:00:00Z")
            p.open_box(self.BOX, POOL)
        return p, runner, out

    def test_each_recorded_step_is_copied_under_the_date_of_the_run(self):
        p, runner, out = self.started()
        self.assertIn("Black box: the history of this run is copied to " + self.BOX, out.out)
        p.record("A5", kargs=["quiet"])
        self.assertIn('"A5"', self.read(self.COPY + "/state.json"))
        self.assertEqual(self.read(self.COPY + "/history.jsonl"), '{"__CURSOR": "a"}\n')  # ADR-0146
        self.assertEqual(runner.mutating_calls().count(["sync"]), 2)  # at the start and after the step

    def test_a_reboot_is_asked_for_after_a_copy_that_holds_it(self):
        p, _, _ = self.started()
        self.put("/proc/sys/kernel/random/boot_id", "boot-1\n")
        with captured():
            continuation.want_reboot(p.ctx, p, "A", lambda q: False)
        self.assertEqual(json.loads(self.read(self.COPY + "/state.json"))["reboot"]["after"], "A")

    def test_without_a_box_nothing_is_copied(self):
        p = progress.Progress(self.make_ctx(helpers.FakeRunner([])), POOL)
        p.start({"home": "x"}, "2026-12-12T10:00:00Z")
        p.record("A5")
        self.assertFalse(self.exists("/mnt/box"))


class FuzzTests(fuzz.ModuleRows, helpers.TestCase):
    module = "progress"
