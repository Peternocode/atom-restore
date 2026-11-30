"""vmtests/scenario.py: the variants of the cached source and what a scenario needs of it (E.20, ADR-0090). The
expected values come from the ADR: a miss of one variant never removes the other's entries."""
import os
import sys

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
        var = "## smartsnap manifest 1\n## entries: path type mode owner group\n. d 0755 root root\n" \
              "./usrlocal d 0755 root root\n"
        return scenario.Source("d", {"Documents/a": {}}, {}, "", {"var": var}, "", {}, ["org.smartsnap.Hello"])

    def test_what_the_source_has_is_not_missing(self):
        self.assertEqual(scenario.missing(self.source(), home=["Documents/a"], var=["usrlocal"],
                                          flatpaks=["org.smartsnap.Hello"]), [])

    def test_what_it_lacks_is_named(self):
        self.assertEqual(scenario.missing(self.source(), home=["Documents/b"], var=["lib/flatpak"],
                                          flatpaks=["org.kde.kcalc"]),
                         ["home: Documents/b", "var: lib/flatpak", "flatpak: org.kde.kcalc"])
