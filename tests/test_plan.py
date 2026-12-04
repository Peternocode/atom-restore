"""tools/plan.py: the order of work derived from the links in the plan (spec 10.1, ADR-0099). The expected values come
from the record and from the plans written here."""
import os
import sys
import unittest

import helpers

sys.path.insert(0, os.path.join(helpers.ROOT, "tools"))
import plan  # noqa: E402

LIMIT = '"limited-by": {"on": "images", "may": "a", "may-not": "b", "lifted-when": "c"}'


def text(*works, closed='["M1"]', rows=""):
    return "%s<!-- closed %s -->\n%s" % (rows, closed, "".join("<!-- work {%s} -->\n" % w for w in works))


class Order(helpers.TestCase):
    def test_a_closed_item_holds_nothing_and_an_open_one_blocks(self):
        items = plan.parse(text('"id": "M2", "after": ["M1"]', '"id": "M3", "after": ["M2"]',
                                '"id": "M4", "waits": ["user"]', '"id": "M5", ' + LIMIT))[0]
        self.assertEqual(plan.groups(items), {"ready": ["M2"], "limited": ["M5"],
                                              "blocked": [("M3", ["after M2"]), ("M4", ["waits: user"])]})


class Form(helpers.TestCase):
    def errors(self, *works, **kw):
        return "\n".join(plan.check(text(*works, **kw)))

    def test_what_the_record_says_the_test_fails_on(self):
        self.assertIn("after M9, which is not in the plan", self.errors('"id": "M2", "after": ["M9"]'))
        self.assertIn("a cycle", self.errors('"id": "M2", "after": ["M3"]', '"id": "M3", "after": ["M2"]'))
        self.assertIn("no link", self.errors('"id": "M2"'))
        self.assertIn("has no 'may-not'", self.errors('"id": "M2", ' + LIMIT.replace('"may-not": "b", ', "")))
        self.assertIn("limited by M1, which is closed", self.errors('"id": "M2", ' + LIMIT.replace('"images"', '"M1"')))
        self.assertIn("M7: a milestone of the table", self.errors(rows="| M7 | x | y |\n"))

    def test_the_plan_of_the_project_has_no_error(self):
        with open(plan.PLAN, encoding="utf-8") as fh:
            self.assertEqual(plan.check(fh.read()), [])


if __name__ == "__main__":
    unittest.main()
