"""The list of differences (spec E.23): the rules of the program are those of the table of E.23, and the rows of the
bundle name every nested subvolume, the person's when config.toml excludes it."""
import json

import helpers
from smartsnap import config, differences

ROW_KEYS = {"what", "name", "paths", "attributes", "kind", "by", "reason", "unless", "when", "size"}  # E.23, the fields


def spec_rules():
    section = helpers.spec_section("### E.23")
    table = section[section.index("| What | Name | Reason | Unless | When |"):section.index("How these rules are checked")]
    rows = [[c.strip() for c in line.split("|")[1:-1]] for line in table.splitlines() if line.startswith("| ")]
    return [tuple(r) for r in rows[1:]]


class ProgramRulesOfTheSpec(helpers.TestCase):
    def test_the_rules_of_the_code_are_the_table_of_e23(self):
        """E.23 names the rules and why; their patterns live in the code only."""
        self.assertEqual([(r.what, r.name, r.reason, r.unless or "", r.when or "") for r in differences.PROGRAM_RULES],
                         spec_rules())

    def test_every_rule_has_patterns_and_names_are_unique(self):
        self.assertTrue(all(r.patterns for r in differences.PROGRAM_RULES))
        names = [r.name for r in differences.PROGRAM_RULES]
        self.assertEqual(len(names), len(set(names)))


class EtcRules(helpers.TestCase):
    def test_a_path_of_etc_falls_under_its_rule(self):
        for path, name in (("passwd", "accounts"), ("shadow-", "accounts"), ("machine-id", "the identity of the computer"),
                           ("hostname", "the identity of the computer"), ("udev/hwdb.bin", "compiled from the image"),
                           ("cups/subscriptions.conf", "the subscriptions of the print server"),
                           ("smartsnap/keys/x.key", "install- or machine-bound"), ("bazzite/image_name", "image bookkeeping"),
                           ("selinux/targeted/policy/policy.33", "policy store"),
                           ("systemd/system.control/user-968.slice.d", "runtime state tied to numeric ids"),
                           ("systemd/system/smartsnap-send.timer", "smartsnap's own generated files")):
            self.assertEqual(differences.etc_rule(path).name, name, path)

    def test_a_rule_of_the_same_machine_holds_unless_the_identity_is_kept(self):
        """E.23, ADR-0061: `unless: same machine` is the answer of the identity of the computer."""
        from smartsnap import restore_etc
        rule = differences.etc_rule("ssh/ssh_host_ed25519_key")
        self.assertEqual(rule.unless, "same machine")
        self.assertEqual((differences.holds(rule, False), differences.holds(rule, True)), (True, False))
        self.assertEqual(restore_etc.never_group("ssh/ssh_host_ed25519_key"), "the identity of the computer")
        self.assertIsNone(restore_etc.never_group("ssh/ssh_host_ed25519_key", same_machine=True))
        self.assertEqual(restore_etc.never_group("fstab", same_machine=True), "install- or machine-bound")
        self.assertIn("lib/chrony/drift", differences.var_never(False))
        self.assertNotIn("lib/chrony/drift", differences.var_never(True))
        self.assertNotIn("lib/NetworkManager/*.lease", differences.var_never(False))  # a pattern: files, not directories
        self.assertIn("log/anaconda", differences.var_never(True))

    def test_the_persons_files_fall_under_none(self):
        """7.6: `smartsnap/config.toml` is the person's; a network profile is decided by comparison."""
        for path in ("smartsnap/config.toml", "NetworkManager/system-connections/home.nmconnection", "locale.conf"):
            self.assertIsNone(differences.etc_rule(path), path)


class BundleRows(helpers.TestCase):
    SUBVOLUMES = [{"subvolume": "home", "path": "pedro/.cache"}, {"subvolume": "var", "path": "lib/machines"}]

    def rows(self, excludes):
        cfg = config.Config(excludes=[config.Exclude(path=p) for p in excludes])
        return differences.rows(cfg, self.SUBVOLUMES)

    def test_the_rules_of_the_program_come_first(self):
        got = self.rows([])
        self.assertEqual([(r["what"], r["name"]) for r in got[:len(differences.PROGRAM_RULES)]],
                         [(r.what, r.name) for r in differences.PROGRAM_RULES])
        self.assertEqual({r["by"] for r in got[:len(differences.PROGRAM_RULES)]}, {"program"})

    def test_a_nested_subvolume_is_the_persons_when_excluded_and_the_systems_otherwise(self):
        got = [r for r in self.rows(["/home/pedro/.cache", "/srv/elsewhere"]) if r["what"] == "subvolume"]
        self.assertEqual([(r["subvolume"], r["name"], r["paths"], r["by"]) for r in got],
                         [("home", "/var/home/pedro/.cache", ["pedro/.cache"], "user"),
                          ("var", "/var/lib/machines", ["lib/machines"], "system")])

    def test_every_row_has_the_fields_of_e23(self):
        for row in self.rows(["/var/home/pedro/.cache"]):
            self.assertEqual(set(row) - {"subvolume"}, ROW_KEYS, row["name"])
            self.assertEqual(row["kind"], "not transferred")
            self.assertEqual(row["attributes"], ["value"] if row["what"] == "kargs" else ["content", "mode", "owner", "xattrs"])
            self.assertIn(row["unless"], (None, "same machine"))

    def test_the_file_is_the_rows_as_json(self):
        cfg = config.Config()
        data = differences.differences_json(cfg, self.SUBVOLUMES)
        self.assertEqual(json.loads(data), {"rules": differences.rows(cfg, self.SUBVOLUMES)})
        self.assertTrue(data.endswith(b"\n"))
