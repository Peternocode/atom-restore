"""tools/zones.py (spec E.15, ADR-0032, ADR-0033): every test file is in exactly one zone of 4.3, from the rule or from
the table of E.15, and the table holds only what the rule cannot place."""
import os
import sys

import helpers

sys.path.insert(0, os.path.join(helpers.ROOT, "tools"))
import zones  # noqa: E402


class EveryTestFileHasAZone(helpers.TestCase):
    def test_every_file_is_placed_once(self):
        table = zones.listed()
        self.assertEqual([p for p in zones.test_files() if not zones.zone_of(p, table)], [], "files in no zone")
        self.assertEqual(sorted(p for p in table if zones.by_rule(p)), [], "rows the rule makes needless")
        self.assertEqual(sorted(set(table) - set(zones.test_files())), [], "rows of files that do not exist")

    def test_the_rule_and_the_table_say_what_they_should(self):
        self.assertEqual(zones.by_rule("tests/test_send.py"), "program")
        self.assertEqual(zones.by_rule("tests/test_vm.py"), "development")
        self.assertEqual(zones.by_rule("tests/test_lint.py"), "development")  # tools/lint.sh
        self.assertEqual(zones.by_rule("vmtests/test_swap.py"), "program")
        self.assertIsNone(zones.by_rule("tests/test_disk_format.py"))
        self.assertEqual(zones.listed()["tests/test_disk_format.py"], "disk formats")

    def test_a_file_is_counted_by_its_tests(self):
        self.assertEqual(zones.count("tests/test_zones.py"), 3)
