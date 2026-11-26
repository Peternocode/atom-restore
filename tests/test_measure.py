"""tools/measure.py and its settings (spec E.15): the modules that mutation testing changes are the modules of data
safety that E.15 names (ADR-0022). The measurements themselves are run by hand, not here."""
import os
import re

import helpers
from helpers import spec_section

try:
    import tomllib
except ImportError:  # Python < 3.11
    tomllib = None


class MutatedModules(helpers.TestCase):
    def test_the_mutated_modules_are_those_e15_names(self):
        if tomllib is None:
            self.skipTest("tomllib needs Python 3.11")
        listed = re.search(r"the owners of E\.10: ((?:`\w+`(?:, )?)+)\)", spec_section("### E.15")).group(1)
        in_spec = set(re.findall(r"`(\w+)`", listed))
        with open(os.path.join(helpers.ROOT, "pyproject.toml"), "rb") as fh:
            paths = tomllib.load(fh)["tool"]["mutmut"]["only_mutate"]
        self.assertEqual({re.fullmatch(r"src/smartsnap/(\w+)\.py", p).group(1) for p in paths}, in_spec)
        self.assertGreaterEqual(len(in_spec), 8)
