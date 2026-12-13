import contextlib
import io
import os
import tempfile
import unittest
from unittest import mock

from helpers import TestCase
from smartsnap import cli, errors, lock


class LockWaitTests(TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self._tmp.name, "atom-restore.lock")

    def tearDown(self):
        self._tmp.cleanup()

    def test_without_waiting_a_busy_lock_is_refused_at_once(self):
        with lock.exclusive(self.path, "exclude add"):
            with self.assertRaises(errors.PreconditionError) as cm:
                with lock.exclusive(self.path, "snapshot"):
                    pass
        self.assertIn("exclude add", str(cm.exception))
        self.assertNotIn("did not finish", str(cm.exception))

    def test_waiting_takes_the_lock_when_it_is_released(self):
        holder = contextlib.ExitStack()
        holder.enter_context(lock.exclusive(self.path, "exclude add"))
        sleeps = []

        def sleep(seconds):
            sleeps.append(seconds)
            holder.close()  # the first command finishes while the second waits

        now, err = [0.0], io.StringIO()
        with lock.exclusive(self.path, "snapshot", wait=600, _sleep=sleep, _clock=lambda: now[0], _err=err):
            with open(self.path) as fh:
                self.assertIn("snapshot", fh.read())  # the file names the new holder
        self.assertEqual(sleeps, [2.0])
        # ADR-0115: the wait is said at once, with the holder and the limit
        self.assertRegex(err.getvalue(), r"^another atom-restore command is running \(pid \d+: exclude add\): "
                                         r"waiting for it to finish, for up to 10 min 00 s more\n$")

    def test_waiting_gives_up_after_the_time_and_says_so(self):
        now = [0.0]

        def sleep(seconds):
            now[0] += seconds

        with lock.exclusive(self.path, "exclude add"):
            with self.assertRaises(errors.PreconditionError) as cm:
                with lock.exclusive(self.path, "snapshot", wait=10, _sleep=sleep, _clock=lambda: now[0],
                                    _err=io.StringIO()):
                    pass
        self.assertIn("did not finish within 10 s", str(cm.exception))
        self.assertIn("exclude add", str(cm.exception))
        self.assertGreaterEqual(now[0], 10)

    def test_a_long_wait_is_said_again_every_five_minutes(self):
        now, err = [0.0], io.StringIO()

        def sleep(seconds):
            now[0] += seconds

        with lock.exclusive(self.path, "exclude add"):
            with self.assertRaises(errors.PreconditionError):
                with lock.exclusive(self.path, "send", wait=600, _sleep=sleep, _clock=lambda: now[0], _err=err):
                    pass
        lines = err.getvalue().splitlines()
        self.assertEqual([line.split(": ", 2)[-1] for line in lines],
                         ["waiting for it to finish, for up to 10 min 00 s more", "still waiting, for up to 5 min 00 s more"])

    def test_without_waiting_nothing_is_said_before_the_refusal(self):
        err = io.StringIO()
        with lock.exclusive(self.path, "exclude add"):
            with self.assertRaises(errors.PreconditionError):
                with lock.exclusive(self.path, "send", _err=err):
                    pass
        self.assertEqual(err.getvalue(), "")

    def test_the_wait_is_never_longer_than_what_is_left(self):
        seen = []
        now = [0.0]

        def sleep(seconds):
            seen.append(seconds)
            now[0] += seconds

        with lock.exclusive(self.path, "x"):
            with self.assertRaises(errors.PreconditionError):
                with lock.exclusive(self.path, "y", wait=3, _sleep=sleep, _clock=lambda: now[0],
                                    _err=io.StringIO()):
                    pass
        self.assertEqual(seen, [2.0, 1.0])

    def test_run_command_passes_the_wait_of_the_profile(self):
        seen = {}

        @contextlib.contextmanager
        def fake(path, what, wait=0.0):
            seen["what"], seen["wait"] = what, wait
            yield

        with mock.patch.object(cli.lockmod, "exclusive", fake), \
                mock.patch.object(cli, "require_preflight", lambda ctx, skip=(): None), \
                mock.patch.object(cli, "cmd_send", lambda ctx, args: 0), \
                mock.patch.object(cli, "cmd_capture", lambda ctx, args: 0), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["send"]), 0)
            self.assertEqual(seen, {"what": "send", "wait": 600})
            self.assertEqual(cli.main(["capture"]), 0)
            self.assertEqual(seen, {"what": "capture", "wait": 0})  # the others still refuse at once

if __name__ == "__main__":
    unittest.main()


class StoppedHolderTests(TestCase):
    """ADR-0144: a holder that is stopped never finishes by itself, and the refusal says what to type."""

    def hint(self, state, holder="pid 42: disk adopt"):
        with tempfile.TemporaryDirectory() as proc:
            os.mkdir(os.path.join(proc, "42"))
            with open(os.path.join(proc, "42", "stat"), "w") as fh:
                fh.write("42 (a (b) c) %s 1 42 42\n" % state)
            return lock.stopped_hint(holder, proc)

    def test_only_a_stopped_process_is_named_so(self):
        self.assertIn("type `fg` in its terminal", self.hint("T"))
        for state in ("S", "R", "D", "Z"):
            self.assertEqual(self.hint(state), "", state)

    def test_nothing_is_said_when_it_cannot_be_told(self):
        self.assertEqual(self.hint("T", holder="unknown"), "")
        self.assertEqual(self.hint("T", holder="pid 43: send"), "")
