"""restore_gate.py: the terminal of a restore held open after a refusal (ADR-0130)."""
import argparse

import helpers

from smartsnap import restore_gate

POOL = helpers.POOL


class HoldTerminalTests(helpers.TestCase):
    """Step 8 of 10.4: the terminal of the continuation is held after a refusal until Enter (ADR-0130)."""

    def hold(self, code, **flags):
        asked = []
        args = argparse.Namespace(**dict(dict(hold_terminal=True, abandon=False), **flags))
        out = helpers.call(restore_gate.hold_terminal, args, code, line=lambda q: asked.append(q))
        return asked, out.err

    def test_a_refusal_in_the_entry_that_asked_for_it_waits_for_enter_and_says_what_it_means(self):
        asked, err = self.hold(3)
        self.assertEqual(asked, ["Press Enter to close this window."])
        self.assertIn("it goes on from this step when the same command is run again", err)
        self.assertIn("restore system --abandon", err)

    def test_nothing_is_held_for_a_success_an_abandon_or_a_run_the_entry_did_not_make(self):
        self.assertEqual(self.hold(0)[0], [])
        self.assertEqual(self.hold(3, abandon=True)[0], [])
        self.assertEqual(self.hold(3, hold_terminal=False)[0], [])
