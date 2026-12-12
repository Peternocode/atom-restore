"""tools/gaps.py: the table of E.20 of what the doubles cannot show (ADR-0125): its form, and that each VM test it
names exists."""
import os
import sys

import helpers

sys.path.insert(0, os.path.join(helpers.ROOT, "tools"))
import gaps  # noqa: E402

TABLE = """\
#### What the doubles cannot show (ADR-0125)

Some words.

| Gap | What it is | Covered by | Changed |
|---|---|---|---|
| one | a thing | none yet | 2026-12-12 |
| two | another | `vmtests/test_resume.py::ResumeTest` | 2026-12-12 |
| three | a third | `vmtests/test_resume.py::NoSuchTest` | 2026-12-12 |
| four | a fourth | said in words | 2026-12-12 |

#### Another section

| Gap | What it is | Covered by | Changed |
|---|---|---|---|
| not | read | none yet | x |
"""


class TableTests(helpers.TestCase):
    def test_the_rows_of_the_section_are_read_and_no_other_table(self):
        found = gaps.rows(TABLE)
        self.assertEqual([row[0] for row in found], ["one", "two", "three", "four"])

    def test_a_named_test_that_is_not_there_or_a_cell_that_names_none_is_reported(self):
        self.assertEqual([gap for gap, _ in gaps.missing(gaps.rows(TABLE))], ["three", "four"])

    def test_the_summary_counts_the_rows_with_no_test(self):
        self.assertEqual(gaps.summary(gaps.rows(TABLE)), "4 rows, 1 with no VM test yet")


class TheSpecTests(helpers.TestCase):
    def test_the_table_of_the_spec_has_rows_and_each_vm_test_it_names_exists(self):
        found = gaps.read()
        self.assertTrue(found, "E.20 has the section `What the doubles cannot show` with its table")
        self.assertEqual(gaps.missing(found), [])
