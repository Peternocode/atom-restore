"""tools/measure.py and its settings (spec E.15): the modules that mutation testing changes are the modules of data
safety that E.15 names (ADR-0022). The measurements themselves are run by hand, not here."""
import json
import os
import re

import helpers
from helpers import spec_section
from test_architecture import builds, modules

try:
    import tomllib
except ImportError:  # Python < 3.11
    tomllib = None


class MutatedModules(helpers.TestCase):
    def test_every_owner_of_a_delete_is_mutated_and_every_other_says_why(self):
        """ADR-0084, F2: the list follows from the owners of the destructive rows."""
        if tomllib is None:
            self.skipTest("tomllib needs Python 3.11")
        with open(os.path.join(helpers.SPEC_DIR, "data", "policies.json"), encoding="utf-8") as fh:
            data = json.load(fh)
        rows = dict(re.findall(r"^\s*\| `([^`]+)` \| (`\w+`(?:, `\w+`)*) \|$", spec_section("### E.10"), re.M))
        owners = {m for command in data["destructive_commands"] for m in re.findall(r"`(\w+)`", rows[command])}
        owners |= {m for p in data["policies"] if p["id"] == "deletes" for m in p["owners"]}
        booting = {name for command in data["boot_commands"] for name in modules()
                   if builds(name, command.split())}  # ADR-0140: what changes what the system boots from
        self.assertIn("wayback", booting)
        owners |= booting
        self.assertTrue(all(data["mutated_besides"].values()))
        self.assertEqual(set(data["mutated_besides"]) & owners, set(), "a reason for what the rule already takes")
        with open(os.path.join(helpers.ROOT, "pyproject.toml"), "rb") as fh:
            paths = tomllib.load(fh)["tool"]["mutmut"]["only_mutate"]
        self.assertEqual(sorted(re.fullmatch(r"src/smartsnap/(\w+)\.py", p).group(1) for p in paths),
                         sorted(owners | set(data["mutated_besides"])))
