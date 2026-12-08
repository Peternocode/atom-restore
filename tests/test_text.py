"""Text for people (ADR-0069): the expected values are those of the prior art named there, `du -h` for the scale and
the precision, the IEC names, and `column -t` for the alignment."""
import datetime
import os
import re
import time
from unittest import mock

import helpers
from smartsnap import text

KIB, MIB, GIB = 1 << 10, 1 << 20, 1 << 30


class WarnTests(helpers.TestCase):
    def test_a_warning_goes_to_stderr_with_its_prefix(self):
        result = helpers.call(text.warn, "the disk is nearly full")
        self.assertEqual((result.out, result.err), ("", "warning: the disk is nearly full\n"))

    def test_no_module_prints_a_warning_of_its_own(self):
        # one place for the policy (M16, ADR-0095): five modules printed theirs to stdout, two to stderr
        found = []
        package = os.path.join(helpers.ROOT, "src", "smartsnap")
        for name in sorted(os.listdir(package)):
            if name.endswith(".py") and name != "text.py":
                with open(os.path.join(package, name), encoding="utf-8") as fh:
                    found += ["%s: %s" % (name, line.strip()) for line in fh if re.search(r"""print\(\s*["']warning""", line)]
        self.assertEqual(found, [], "use text.warn")


class SizeTests(helpers.TestCase):
    def test_bytes_below_one_kib(self):
        self.assertEqual([text.human_size(n) for n in (0, 1, 1023)], ["0 B", "1 B", "1023 B"])

    def test_one_decimal_below_ten_none_from_ten_on_as_du_h(self):
        """`du -h`: 4.0K, 9.9K, 10K, 512M, 1.5G."""
        self.assertEqual([text.human_size(n) for n in (4 * KIB, int(9.9 * KIB), 10 * KIB, 512 * MIB, int(1.5 * GIB))],
                         ["4.0 KiB", "9.9 KiB", "10 KiB", "512 MiB", "1.5 GiB"])

    def test_the_largest_unit_in_which_the_value_is_at_least_one(self):
        """E.18: 144 KiB was once shown as "0.0 GiB"; ADR-0069: 300 MiB is not "0.3 GiB"."""
        self.assertEqual([text.human_size(n) for n in (147456, 300 * MIB, 2000 * GIB)], ["144 KiB", "300 MiB", "2.0 TiB"])

    def test_rounded_to_the_nearest_and_carried_to_the_next_unit(self):
        self.assertEqual(text.human_size(int(931.5 * GIB)), "932 GiB")
        self.assertEqual(text.human_size(1024 * MIB - 1), "1.0 GiB")
        self.assertEqual(text.human_size(int(4.94 * GIB)), "4.9 GiB")


class DurationTests(helpers.TestCase):
    def test_seconds_then_minutes_then_hours(self):
        self.assertEqual([text.duration(s) for s in (4.4, 59.6, 3600 * 2 + 61)], ["4 s", "1 min 00 s", "2 h 01 min"])


class TimeTests(helpers.TestCase):
    NOON_UTC = datetime.datetime(2026, 11, 29, 12, 0, 5, tzinfo=datetime.timezone.utc)

    def at(self, zone):
        self.addCleanup(time.tzset)
        patch = mock.patch.dict(os.environ, {"TZ": zone})
        self.addCleanup(patch.stop)
        patch.start()
        time.tzset()

    def test_a_name_put_aside_has_the_local_time_and_its_offset(self):
        self.at("<+03>-3")
        self.assertEqual(text.aside_stamp(self.NOON_UTC), "20261129T150005+0300")
        self.assertEqual(text.stored_time(self.NOON_UTC), "2026-11-29T12:00:05Z")

    def test_a_stored_time_is_read_back_and_another_text_is_not(self):
        self.assertEqual(text.parse_stored_time("2026-11-29T12:00:05Z"), self.NOON_UTC)
        self.assertIsNone(text.parse_stored_time("2026-11-29 12:00"))
        self.assertIsNone(text.parse_stored_time(None))


class ColumnTests(helpers.TestCase):
    def test_columns_as_wide_as_their_content_two_spaces_apart(self):
        self.assertEqual(text.columns([("a", "bb", "x"), ("ccc", "d", "yy")]), ["a    bb  x", "ccc  d   yy"])

    def test_right_aligned_columns_and_an_indent(self):
        self.assertEqual(text.columns([("1.5 GiB", "/a"), ("10 GiB", "/b")], "  ", right=(0,)),
                         ["  1.5 GiB  /a", "   10 GiB  /b"])

    def test_the_last_column_is_not_padded_and_nothing_gives_nothing(self):
        self.assertEqual(text.columns([("a", ""), ("bb", "c")]), ["a", "bb  c"])
        self.assertEqual(text.columns([]), [])
