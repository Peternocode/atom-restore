import contextlib
import io
import sys
import unittest
from unittest import mock

import helpers
from helpers import FakeStdin
from smartsnap import ui


class ConfirmTests(helpers.TestCase):
    def ask(self, stdin, yes=False):
        out = io.StringIO()
        with mock.patch.object(sys, "stdin", stdin), contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            return ui.confirm("Really?", yes)

    def test_yes_flag(self):
        self.assertTrue(self.ask(FakeStdin(False), yes=True))

    def test_without_a_terminal_the_answer_is_no(self):
        self.assertFalse(self.ask(FakeStdin(False, "y\n")))

    def test_answers(self):
        self.assertTrue(self.ask(FakeStdin(True, "y\n")))
        self.assertTrue(self.ask(FakeStdin(True, "YES\n")))
        self.assertFalse(self.ask(FakeStdin(True, "n\n")))
        self.assertTrue(self.ask(FakeStdin(True, "\ny\n")))  # an empty line asks again (ADR-0134)
        self.assertFalse(self.ask(FakeStdin(True, "\n\nn\n")))
        self.assertFalse(self.ask(FakeStdin(True, "")))  # end of input
        self.assertFalse(self.ask(None))

class TerminalLineTests(helpers.TestCase):
    def test_the_question_goes_to_stderr_and_nothing_is_asked_without_a_terminal(self):
        out = helpers.call(ui.terminal_line, "Take these? [Y/n]", stdin=FakeStdin(True, " y \n"))
        self.assertEqual((out.code, out.out, out.err), ("y", "", "Take these? [Y/n] "))
        out = helpers.call(ui.terminal_line, "Take these? [Y/n]", stdin=FakeStdin(False, "y\n"))
        self.assertEqual((out.code, out.err), (None, ""))
        self.assertIsNone(helpers.call(ui.terminal_line, "q", stdin=FakeStdin(True, "")).code)  # end of input

    def test_what_was_typed_before_the_question_is_dropped(self):
        """ADR-0153: dropped before the question is printed, so the answer to it is kept."""
        order = []
        stdin = FakeStdin(True, "y\n")
        with mock.patch.object(ui.termios, "tcflush", lambda fd, queue: order.append((fd, queue))):
            out = helpers.call(ui.terminal_line, "Apply?", stdin=stdin)
        self.assertEqual((order, out.code), ([(stdin, ui.termios.TCIFLUSH)], "y"))

    def test_ctrl_c_is_no_answer(self):
        stdin = FakeStdin(True)
        stdin.readline = mock.Mock(side_effect=KeyboardInterrupt)
        self.assertIsNone(helpers.call(ui.terminal_line, "Apply?", stdin=stdin).code)


class ChooseTests(helpers.TestCase):
    """The template of section 8, with three items; the defaults are on, off, on."""

    def choose(self, typed, answered=False, count=3):
        typed, asked, state = list(typed), [], [True, False, True][:count]

        def line(question):
            asked.append(question)
            return typed.pop(0) if typed else None

        def toggle(n):
            state[n - 1] = not state[n - 1]
        out = helpers.call(ui.choose, line, count, lambda: ["table %s" % state], toggle, answered)
        return out, asked, state

    def test_enter_or_y_takes_the_defaults(self):
        for typed in ("", "y", "YES"):
            out, asked, state = self.choose([typed])
            self.assertEqual((out.code, asked, state), (True, ["Take these? [Y/n]"], [True, False, True]))

    def test_numbers_switch_and_the_table_is_shown_after_each_change(self):
        out, asked, state = self.choose(["n", "1, 2", "2", "", "y"])
        self.assertEqual((out.code, state), (True, [False, False, True]))
        self.assertEqual(out.out.splitlines(), ["table [True, False, True]", "table [False, True, True]",
                                                "table [False, False, True]"])
        self.assertEqual(asked[-1], "Apply? [y/n/q]")

    def test_apply_has_no_default_and_n_returns_to_the_numbers(self):
        out, asked, _ = self.choose(["n", "", "", "n", "", "y"])
        self.assertTrue(out.code)
        self.assertEqual(asked, ["Take these? [Y/n]", "Numbers to switch (1-3), an empty line ends:", "Apply? [y/n/q]",
                                 "Apply? [y/n/q]", "Numbers to switch (1-3), an empty line ends:", "Apply? [y/n/q]"])
        self.assertIn("Please answer n or q or y.", out.err)

    def test_numbers_out_of_range_are_asked_again(self):
        out, _, state = self.choose(["n", "0", "4", "1 a", "-1", "3", "", "y"])
        self.assertEqual((out.code, state), (True, [True, False, False]))
        self.assertEqual(out.err.count("Please give numbers from 1 to 3."), 4)

    def test_q_or_no_answer_stops(self):
        for typed in (["n", "", "q"], ["n", "1"], ["n"], []):
            self.assertFalse(self.choose(typed)[0].code, typed)

    def test_answers_of_an_earlier_run_ask_only_apply(self):
        out, asked, _ = self.choose(["y"], answered=True)
        self.assertEqual((out.code, asked), (True, ["Apply? [y/n/q]"]))
        self.assertIn("(the answers of an earlier run)", out.out)

    def test_nothing_to_choose_asks_only_apply_with_no_default(self):
        for typed, result, count in ((["y"], True, 1), (["n"], False, 1), ([""], False, 2)):  # an empty line asks again
            out, asked, _ = self.choose(typed, count=0)
            self.assertEqual((out.code, asked[:1], len(asked)), (result, ["Apply? [y/n]"], count))


if __name__ == "__main__":
    unittest.main()
