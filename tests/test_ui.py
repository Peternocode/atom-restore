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
        with mock.patch.object(sys, "stdin", stdin), contextlib.redirect_stdout(out):
            return ui.confirm("Really?", yes)

    def test_yes_flag(self):
        self.assertTrue(self.ask(FakeStdin(False), yes=True))

    def test_without_a_terminal_the_answer_is_no(self):
        self.assertFalse(self.ask(FakeStdin(False, "y\n")))

    def test_answers(self):
        self.assertTrue(self.ask(FakeStdin(True, "y\n")))
        self.assertTrue(self.ask(FakeStdin(True, "YES\n")))
        self.assertFalse(self.ask(FakeStdin(True, "n\n")))
        self.assertFalse(self.ask(FakeStdin(True, "\n")))
        self.assertFalse(self.ask(FakeStdin(True, "")))  # end of input
        self.assertFalse(self.ask(None))

if __name__ == "__main__":
    unittest.main()
