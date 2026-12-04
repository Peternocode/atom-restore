"""transfer.py: the progress of a long transfer, read beside the stream (M16, ADR-0093). The /proc here is a tree of
the test's own, with the fields proc(5) gives; the size of a stream against `rchar` was measured in the VM."""
import io
import os
import shutil
import tempfile
import time
import unittest

import fuzz
import helpers
from smartsnap import transfer


class FakeProc:
    """A /proc of a few processes: {pid: (parent, argv, rchar or None)}."""

    def __init__(self, processes):
        self.root = tempfile.mkdtemp()
        for pid, (parent, argv, rchar) in processes.items():
            self.set(pid, parent, argv, rchar)

    def set(self, pid, parent, argv, rchar):
        d = os.path.join(self.root, str(pid))
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "stat"), "w") as fh:
            fh.write("%d (%s) S %d %d 0 0 -1\n" % (pid, os.path.basename(argv[0])[:15], parent, pid))
        with open(os.path.join(d, "cmdline"), "w") as fh:
            fh.write("\0".join(argv) + "\0")
        if rchar is not None:
            with open(os.path.join(d, "io"), "w") as fh:
                fh.write("rchar: %d\nwchar: 0\nsyscr: 1\n" % rchar)

    def close(self):
        shutil.rmtree(self.root)


class Tty(io.StringIO):
    def isatty(self):
        return True


GIB = 1 << 30


class ReadingTests(helpers.TestCase):
    def setUp(self):
        self.proc = FakeProc({
            100: (1, ["python3", "atom-restore"], 10),
            200: (100, ["/bin/sh", "-c", "btrfs send a | btrfs receive b"], 5),
            300: (200, ["btrfs", "receive", "/pool/_btrbk_snap/"], 3 * GIB),
            301: (200, ["btrfs", "send", "/disk/home.1"], 7),
            400: (1, ["btrfs", "receive", "/elsewhere"], 9 * GIB),  # not below this process
        })
        self.addCleanup(self.proc.close)

    def test_the_parent_comes_after_a_name_with_spaces_and_parentheses(self):
        self.assertEqual(transfer.parse_stat_ppid("42 (a) b (c) S 7 42 42 0"), 7)
        self.assertIsNone(transfer.parse_stat_ppid("garbage"))

    def test_only_the_receives_below_this_process_are_counted(self):
        self.assertEqual(list(transfer.receivers(100, self.proc.root)), [300])

    def test_each_receive_counts_at_its_highest_and_one_after_another_add_up(self):
        counter = transfer.Counter(100, self.proc.root)
        self.assertEqual(counter.sample(), 3 * GIB)
        self.proc.set(300, 200, ["btrfs", "receive", "/pool"], None)  # gone: its last reading stays
        os.remove(os.path.join(self.proc.root, "300", "io"))
        self.proc.set(302, 200, ["btrfs", "receive", "/pool"], GIB)  # the next subvolume of btrbk
        self.assertEqual(counter.sample(), 4 * GIB)

    def test_rchar_is_read_and_nothing_else(self):
        self.assertEqual(transfer.parse_io("rchar: 2716\nwchar: 0\n"), 2716)
        self.assertIsNone(transfer.parse_io("wchar: 5\n"))


class TextTests(helpers.TestCase):
    def test_without_a_size_bytes_and_rate_only(self):
        self.assertEqual(transfer.line("B1 receiving home", GIB, 2.0), "B1 receiving home: 1.0 GiB, 512 MiB/s")

    def test_with_a_size_its_share_and_the_time_left(self):
        self.assertEqual(transfer.line("B7 receiving var", GIB, 2.0, 4 * GIB),
                         "B7 receiving var: 1.0 GiB, 512 MiB/s, 25 % of about 4.0 GiB, about 6 s left")

    def test_a_share_never_says_100_before_the_end(self):
        self.assertIn("99 % of about 1.0 GiB", transfer.line("x", 2 * GIB, 1.0, GIB))
        self.assertNotIn("left", transfer.line("x", 2 * GIB, 1.0, GIB))

    def test_the_end_line_and_the_durations(self):
        self.assertEqual(transfer.end_line("x", 3 * GIB, 150.0), "x: 3.0 GiB in 2 min 30 s (20 MiB/s)")
        self.assertEqual([transfer.duration(s) for s in (4.4, 59.6, 3600 * 2 + 61)], ["4 s", "1 min 00 s", "2 h 01 min"])


class WatchTests(helpers.TestCase):
    def setUp(self):
        self.proc = FakeProc({100: (1, ["python3"], 0), 300: (100, ["btrfs", "receive", "/p"], GIB)})
        self.addCleanup(self.proc.close)

    def test_off_a_terminal_only_the_end_line(self):
        stream, out = io.StringIO(), io.StringIO()
        with transfer.watch("B1 receiving home", stream=stream, out=out, proc=self.proc.root, root=100, interval=0.01):
            time.sleep(0.05)
        self.assertEqual(stream.getvalue(), "")
        self.assertRegex(out.getvalue(), r"^B1 receiving home: 1\.0 GiB in \d+ s \(.*/s\)\n$")

    def test_on_a_terminal_one_line_rewritten_then_cleared(self):
        stream, out = Tty(), io.StringIO()
        with transfer.watch("B1 receiving home", stream=stream, out=out, proc=self.proc.root, root=100, interval=0.01):
            deadline = time.monotonic() + 5
            while "receiving" not in stream.getvalue() and time.monotonic() < deadline:
                time.sleep(0.01)
        text = stream.getvalue()
        self.assertTrue(text.startswith("\r\033[K  B1 receiving home: 1.0 GiB, "), text)
        self.assertTrue(text.endswith("\r\033[K"))
        self.assertNotIn("\n", text)
        self.assertIn("1.0 GiB in", out.getvalue())

    def test_nothing_received_nothing_said(self):
        stream, out = Tty(), io.StringIO()
        with transfer.watch("x", stream=stream, out=out, proc=self.proc.root, root=999, interval=0.01):
            time.sleep(0.03)
        self.assertEqual((stream.getvalue(), out.getvalue()), ("", ""))

    def test_a_failed_transfer_has_no_end_line(self):
        out = io.StringIO()
        with self.assertRaises(RuntimeError):
            with transfer.watch("x", stream=io.StringIO(), out=out, proc=self.proc.root, root=100, interval=1):
                raise RuntimeError("receive failed")
        self.assertEqual(out.getvalue(), "")


class FuzzTests(fuzz.ModuleRows, helpers.TestCase):
    module = "transfer"


if __name__ == "__main__":
    unittest.main()
