"""The list of differences (spec E.23): the rules of the program are those of the table of E.23, and the rows of the
bundle name every nested subvolume, the person's when config.toml excludes it."""
import json

import fuzz
import helpers
from smartsnap import cli, config, differences, fstree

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
                           ("atom-restore/keys/x.key", "install- or machine-bound"), ("bazzite/image_name", "image bookkeeping"),
                           ("selinux/targeted/policy/policy.33", "policy store"),
                           ("systemd/system.control/user-968.slice.d", "runtime state tied to numeric ids"),
                           ("systemd/system/atom-restore-send.timer", "atom-restore's own generated files")):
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
        """7.6: `atom-restore/config.toml` is the person's; a network profile is decided by comparison."""
        for path in ("atom-restore/config.toml", "NetworkManager/system-connections/home.nmconnection", "locale.conf"):
            self.assertIsNone(differences.etc_rule(path), path)


class FuzzTests(fuzz.ModuleRows, helpers.TestCase):
    module = "differences"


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


class Sizes(helpers.World):
    """ADR-0070: the rules of var and the nested subvolumes are measured as `du -sx` counts them; /etc and the kernel
    arguments are not."""

    def test_a_rule_of_var_is_the_sum_of_what_its_patterns_find(self):
        self.put("/var/cache/a", "x" * 50000)
        self.put("/var/lib/NetworkManager/one.lease", "x" * 9000)
        self.put("/var/lib/machines/m", "x" * 7000)
        sizes = differences.measure(self.make_ctx(helpers.FakeRunner([])), [{"subvolume": "var", "path": "lib/machines"}])

        def blocks(*paths):
            return sum(fstree.allocated(self.path(p)) for p in paths)
        self.assertEqual(sizes[("var", "caches and temporary files")], blocks("/var/cache"))
        self.assertEqual(sizes[("var", "network leases")], blocks("/var/lib/NetworkManager/one.lease"))
        self.assertEqual(sizes[("subvolume", "/var/lib/machines")], blocks("/var/lib/machines"))
        self.assertEqual(sizes[("var", "the drift of the clock")], 0)
        self.assertNotIn(("var", "another subvolume"), sizes)  # /var/home is the subvolume home, restored by phase B
        self.assertFalse([k for k in sizes if k[0] in ("etc", "kargs")])

    def test_the_rows_carry_the_sizes(self):
        found = differences.rows(config.Config(), [{"subvolume": "var", "path": "lib/machines"}],
                                 {("var", "caches and temporary files"): 5, ("subvolume", "/var/lib/machines"): 7})
        by_name = {r["name"]: r["size"] for r in found}
        self.assertEqual((by_name["caches and temporary files"], by_name["/var/lib/machines"], by_name["accounts"]),
                         (5, 7, None))


class Lines(helpers.TestCase):
    """ADR-0070: a heading per group, the largest first, sizes aligned to the right, nothing left out."""
    SUBVOLUMES = [{"subvolume": "home", "path": "pedro/.cache"}, {"subvolume": "var", "path": "lib/machines"}]

    def lines(self, sizes, reasons=False):
        cfg = config.Config(excludes=[config.Exclude(path="/var/home/pedro/.cache")])
        return differences.lines(differences.rows(cfg, self.SUBVOLUMES, sizes), reasons)

    def test_every_row_is_a_line_under_its_heading(self):
        got = self.lines({})
        headings = [g for g, _ in differences.GROUPS]
        self.assertEqual([x for x in got if not x.startswith(" ")], [h + ":" for h in headings])
        self.assertEqual(len(got) - len(headings), len(differences.PROGRAM_RULES) + len(self.SUBVOLUMES))
        self.assertIn("  /var/home/pedro/.cache", got[got.index(headings[0] + ":") + 1])

    def test_the_largest_first_and_the_sizes_aligned(self):
        got = self.lines({("var", "the state of systemd"): 3 << 20, ("var", "caches and temporary files"): 410 << 20,
                          ("var", "network leases"): 8192})
        start = got.index(differences.GROUPS[2][0] + ":") + 1
        self.assertEqual(got[start:start + 3], ["  410 MiB  caches and temporary files (cache, tmp)",
                                                "  3.0 MiB  the state of systemd (lib/systemd)",
                                                "  8.0 KiB  network leases (lib/NetworkManager/*.lease)"])
        self.assertTrue(got[start + 3].startswith("           "), got[start + 3])  # no size: blank in its column

    def test_the_conditions_and_the_reasons(self):
        got = self.lines({}, reasons=True)
        machine = [x for x in got if x.lstrip().startswith("the identity of the computer")][0]
        self.assertTrue(machine.endswith("; the backup's if you keep its identity"), machine)
        self.assertIn("  written by both systems (any file that both systems changed)", got)
        rule = differences.etc_rule("fstab")
        self.assertEqual(got[got.index([x for x in got if x.lstrip().startswith(rule.name + " (")][0]) + 1].strip(),
                         rule.reason)


class Command(helpers.World):
    """`atom-restore differences` prints the list of the last capture; `--json` the file (section 8)."""

    def run_it(self, *argv):
        args = cli.build_parser().parse_args(["differences"] + list(argv))
        return helpers.call(differences.cmd_differences, self.make_ctx(helpers.FakeRunner([])), args)

    def test_the_list_of_the_last_capture_and_its_json(self):
        data = differences.differences_json(config.Config(), [], {("var", "caches and temporary files"): 2 << 30})
        self.put(differences.LAST, data.decode())
        text = self.run_it()
        self.assertIn("  2.0 GiB  caches and temporary files (cache, tmp)", text.out)
        self.assertIn("           nothing in them is the person's", text.out)
        self.assertEqual(json.loads(self.run_it("--json").out), json.loads(data))

    def test_without_a_capture_it_says_what_writes_the_list(self):
        self.put(differences.LAST, '{"rules": [{"what": 1}]}')
        self.assertIn("written by `atom-restore send`", str(self.run_it().code))
