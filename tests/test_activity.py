import io
import threading
import unittest

import helpers
from smartsnap import activity


class Clock:
    """The time the step reads: `now` is set by the test; the waits of the thread are real and short."""

    def __init__(self, now=0.0):
        self.now = now

    def __call__(self):
        return self.now


class Lines(helpers.TestCase):
    def test_the_line_names_the_step_its_count_and_its_time(self):
        self.assertEqual(activity.line("comparing", 1234, "entries", 125.0), "comparing: 1234 entries, 2 min 05 s")
        self.assertEqual(activity.line("copying x", 0, None, 3.0), "copying x: 3 s")

    def test_the_end_line(self):
        self.assertEqual(activity.end_line("comparing", 1234, "entries", 125.0), "comparing: 1234 entries in 2 min 05 s")
        self.assertEqual(activity.end_line("copying x", 0, None, 3.0), "copying x: 3 s")


class Activity(helpers.TestCase):
    """ADR-0115: a line on a terminal after the delay, cleared at the end; an end line after the delay on a terminal
    or not; nothing for a quick step or a failed one."""

    def run_step(self, stream, seconds, *, fail=False, delay=0.01):
        clock, out = Clock(), io.StringIO()
        shown = threading.Event()
        original = stream.write

        def write(text):
            original(text)
            if "entries" in text:
                shown.set()
        stream.write = write
        try:
            with activity.activity("comparing", "entries", stream=stream, out=out, clock=clock,
                                   delay=delay, interval=0.01) as act:
                act.add(3)
                clock.now = seconds
                if delay < seconds and stream.isatty():
                    self.assertTrue(shown.wait(5), "the line is shown once the step has run the delay")
                if fail:
                    raise RuntimeError("boom")
        except RuntimeError:
            pass
        return out.getvalue()

    def test_a_long_step_on_a_terminal_shows_a_line_clears_it_and_ends_with_a_line(self):
        stream = helpers.Tty()
        out = self.run_step(stream, 125.0)
        self.assertIn("\r\033[K  comparing: 3 entries, 2 min 05 s", stream.getvalue())
        self.assertTrue(stream.getvalue().endswith("\r\033[K"), "the line is cleared at the end")
        self.assertEqual(out, "comparing: 3 entries in 2 min 05 s\n")

    def test_off_a_terminal_only_the_end_line(self):
        stream = io.StringIO()
        out = self.run_step(stream, 125.0)
        self.assertEqual(stream.getvalue(), "")
        self.assertEqual(out, "comparing: 3 entries in 2 min 05 s\n")

    def test_a_quick_step_shows_nothing(self):
        stream = helpers.Tty()
        out = self.run_step(stream, 0.5, delay=1.0)
        self.assertEqual((stream.getvalue(), out), ("", ""))

    def test_a_failed_step_has_no_end_line_and_its_line_is_cleared(self):
        stream = helpers.Tty()
        out = self.run_step(stream, 125.0, fail=True)
        self.assertEqual(out, "")
        self.assertTrue(stream.getvalue().endswith("\r\033[K"))

    def test_the_default_delay_is_a_second(self):
        """Nielsen's limit, where a wait is noticed (the record's prior art)."""
        self.assertEqual((activity.DELAY, activity.INTERVAL), (1.0, 1.0))


if __name__ == "__main__":
    unittest.main()
