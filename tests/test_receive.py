"""receive.py: the program's own unfinished receive (ADR-0129)."""
import helpers
from smartsnap import progress, receive

POOL = helpers.POOL
PATH = POOL + "/_btrbk_snap/home.20261120T1200"
UNFINISHED = (["btrfs", "subvolume", "show"], 0, "x\n\tName: x\n\tSubvolume ID: 300\n\tReceived UUID: \t\t-\n", "")
WHOLE = (["btrfs", "subvolume", "show"], 0, "x\n\tName: x\n\tSubvolume ID: 300\n\tReceived UUID: \t\tabc\n", "")


class OwnUnfinishedTests(helpers.World):
    """ADR-0129 item 5: three conditions, all of them: recorded as begun, there, and no Received UUID."""

    def ask(self, show, recorded=True, there=True):
        if there:
            self.put(PATH + "/file", "x")
        ctx = self.make_ctx(helpers.FakeRunner([show]))
        p = progress.Progress(ctx, POOL)
        p.start({}, "2026-11-20T12:00:00Z")
        if recorded:
            receive.begin_receive(p, PATH)
        return receive.own_unfinished(ctx, p, PATH)

    def test_the_begun_receive_without_a_received_uuid_is_the_programs_own(self):
        self.assertTrue(self.ask(UNFINISHED))

    def test_a_whole_one_an_unrecorded_one_or_none_is_not(self):
        self.assertFalse(self.ask(WHOLE))
        self.assertFalse(self.ask(UNFINISHED, recorded=False))

    def test_nothing_there_is_not(self):
        self.assertFalse(self.ask(UNFINISHED, there=False))
