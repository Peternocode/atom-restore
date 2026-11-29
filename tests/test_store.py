"""`store`, the one serialization of the program's own files (spec 4.3 "Formats", ADR-0079, ADR-0084)."""
import unittest

from smartsnap import store


class DumpsTests(unittest.TestCase):
    def test_indented_by_two_keys_sorted_and_a_newline_at_the_end(self):
        self.assertEqual(store.dumps({"b": 1, "a": [True, None]}),
                         b'{\n  "a": [\n    true,\n    null\n  ],\n  "b": 1\n}\n')

    def test_nan_and_infinity_are_refused_not_written(self):
        for value in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                store.dumps({"x": value})

    def test_text_outside_ascii_and_a_name_that_is_not_utf8_are_escaped(self):
        self.assertEqual(store.dumps({"b": "é", "p": "/x/\udcff"}), b'{\n  "b": "\\u00e9",\n  "p": "/x/\\udcff"\n}\n')

if __name__ == "__main__":
    unittest.main()
