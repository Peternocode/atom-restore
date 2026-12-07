"""vmtests/scenario.py: the variants of the cached source and what a scenario needs of it (E.20, ADR-0090). The
expected values come from the ADR: a miss of one variant never removes the other's entries."""
import json
import os
import subprocess
import sys
import tempfile

import helpers

sys.path.insert(0, os.path.join(helpers.ROOT, "vmtests"))
import scenario  # noqa: E402

NAMES = ["base.qcow2", "cache-0123456789abcdef.qcow2", "cache-0123456789abcdef.json",
         "cache-full-1111111111111111.qcow2", "cache-full-1111111111111111.json",
         "cache-full-1111111111111111.json.tdiff.gz", "cache-small-2222222222222222.qcow2",
         "cache-small-2222222222222222.json"]


class Variants(helpers.TestCase):
    def test_a_miss_removes_its_own_and_the_old_format_never_the_other_variants(self):
        full = scenario.stale_entries(NAMES, "full")
        small = scenario.stale_entries(NAMES, "small")
        self.assertFalse([n for n in full if n.startswith("cache-small-")])
        self.assertFalse([n for n in small if n.startswith("cache-full-")])
        for removed in (full, small):
            self.assertIn("cache-0123456789abcdef.qcow2", removed)
            self.assertNotIn("base.qcow2", removed)
        self.assertIn("cache-full-1111111111111111.json.tdiff.gz", full)

    def test_every_variant_is_its_own_name(self):
        self.assertEqual(len(set(scenario.VARIANTS)), len(scenario.VARIANTS))
        for v in scenario.VARIANTS:
            self.assertNotIn("-", v)  # a name with a dash would be the prefix of another


class Missing(helpers.TestCase):
    def source(self):
        var = "## atom-restore manifest 1\n## entries: path type mode owner group\n. d 0755 root root\n" \
              "./usrlocal d 0755 root root\n"
        return scenario.Source("d", {"Documents/a": {}}, {}, "", {"var": var}, "", {}, ["org.example.Hello"])

    def test_what_the_source_has_is_not_missing(self):
        self.assertEqual(scenario.missing(self.source(), home=["Documents/a"], var=["usrlocal"],
                                          flatpaks=["org.example.Hello"]), [])

    def test_what_it_lacks_is_named(self):
        self.assertEqual(scenario.missing(self.source(), home=["Documents/b"], var=["lib/flatpak"],
                                          flatpaks=["org.kde.kcalc"]),
                         ["home: Documents/b", "var: lib/flatpak", "flatpak: org.kde.kcalc"])


ASKER = """
import sys
for text in sys.argv[1:]:
    sys.stdout.write(text + " [y/N] ")
    sys.stdout.flush()
    print("typed:" + sys.stdin.readline().strip())
"""


class Terminal(helpers.TestCase):
    """The program that answers the questions by their text (ADR-0114), run on a terminal as in the VM."""

    def run_asker(self, pairs, *questions):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "asker.py")
            with open(path, "w") as fh:
                fh.write(ASKER)
            done = subprocess.run([sys.executable, "-I", "-c", scenario.PTY, json.dumps(pairs), sys.executable, path]
                                  + list(questions), capture_output=True, text=True, timeout=60)
        return done.returncode, done.stdout

    def test_each_answer_goes_to_the_question_that_has_its_text(self):
        code, out = self.run_asker([["pool", "y"], ["copy", "n"]], "The pool, Do this?", "Make the copy?")
        self.assertEqual(code, 0, out)
        self.assertRegex(out, r"Do this\? \[y/N\] y\s+typed:y")
        self.assertRegex(out, r"copy\? \[y/N\] n\s+typed:n")

    def test_a_question_with_no_pair_stops_the_run_and_is_named(self):
        code, out = self.run_asker([["pool", "y"]], "The pool?", "A new question?")
        self.assertEqual(code, 99, out)
        self.assertIn("UNEXPECTED QUESTION", out)
        self.assertIn("A new question?", out)

    def test_a_pair_the_program_never_asked_is_named(self):
        code, out = self.run_asker([["pool", "y"], ["gone", "n"]], "The pool?")
        self.assertEqual(code, 98, out)
        self.assertIn("UNUSED ANSWERS", out)
        self.assertIn("gone", out)

    def test_the_pairs_are_taken_in_the_order_of_the_questions(self):
        code, out = self.run_asker([["second", "y"], ["first", "n"]], "first?", "second?")
        self.assertEqual(code, 99, out)  # the first question meets the pair of the second
