"""vmtests/tdiff.py: the reading of manifests of the recipe and the check of T-diff (10.5 step 5, E.20, ADR-0088).
The run is in the VM; the expected values here come from the rules of E.23 and the test itself."""
import os
import re
import sys

import helpers

sys.path.insert(0, os.path.join(helpers.ROOT, "vmtests"))
import tdiff  # noqa: E402

MANIFEST = """## atom-restore manifest 1
## entries: path type mode owner group
. d 0755 root root
./a b c f 0644 root root
./lib d 0755 root root
./lib/x f 0600 tester tester
./l l 0777 root root
## links: path -> target
./l -> a b c
## sha256
aa  ./a b c
\\bb  ./lib/new\\nline
cc  ./lib/x
## xattrs
# file: ./a b c
security.selinux="system_u:object_r:etc_t:s0"
user.tag="x"

# file: ./lib/x
security.selinux="system_u:object_r:var_lib_t:s0"

"""


def entry(content="aa", mode="0644", owner="root:root", xattrs=(), kind="f"):
    return {"type": kind, "mode": mode, "owner": owner, "content": content, "xattrs": tuple(xattrs)}


def rule(what, name, paths, **kw):
    return dict({"what": what, "name": name, "paths": paths, "attributes": ["content", "mode", "owner", "xattrs"],
                 "unless": None, "when": None}, **kw)


class Parse(helpers.TestCase):
    def test_every_part_lands_on_its_entry(self):
        got = tdiff.parse(MANIFEST.replace("\\bb  ./lib/new\\nline\n", ""))
        self.assertEqual(sorted(got), ["", "a b c", "l", "lib", "lib/x"])
        self.assertEqual(got["a b c"], entry(xattrs=['security.selinux="system_u:object_r:etc_t:s0"', 'user.tag="x"']))
        self.assertEqual(got["l"]["content"], "a b c")
        self.assertEqual(got["lib/x"]["owner"], "tester:tester")

    def test_a_name_that_sha256sum_escaped_is_read_back(self):
        text = MANIFEST.replace("./lib d 0755", "./lib/new\nline f 0644 root root\n./lib d 0755")
        self.assertEqual(tdiff.parse(text)["lib/new\nline"]["content"], "bb")


class Check(helpers.TestCase):
    def test_an_entry_the_backup_has_and_the_restored_system_lacks_is_not_explained(self):
        trees = {"var": ({"lib/a": entry()}, {}, {})}
        self.assertEqual(tdiff.check(trees, [], [], {}), [("var", "lib/a", ("presence",), "not explained")])

    def test_a_rule_of_var_holds_below_its_directory_and_anything_but_the_backups_entry_is_explained(self):
        rules = [rule("var", "the state of systemd", ["lib/systemd"])]
        for restored in (entry("ff"), entry("written since")):
            trees = {"var": ({"lib/systemd/x": entry("ss")}, {"lib/systemd/x": entry("ff")}, {"lib/systemd/x": restored})}
            self.assertEqual(tdiff.check(trees, rules, [], {}), [])

    def test_a_rule_that_holds_while_the_backups_entry_came_is_a_line(self):
        rules = [rule("var", "the state of systemd", ["lib/systemd"])]
        backup = entry("ss")
        trees = {"var": ({"lib/systemd/x": backup}, {"lib/systemd/x": entry("ff")}, {"lib/systemd/x": backup})}
        [line] = tdiff.check(trees, rules, [], {})
        self.assertIn("the backup's came", line[3])

    def test_a_rule_of_etc_is_matched_as_written_not_below(self):
        rules = [rule("etc", "accounts", ["passwd"])]
        trees = {"etc": ({"passwd/x": entry("s")}, {}, {"passwd/x": entry("r")})}
        self.assertEqual(tdiff.check(trees, rules, [], {})[0][3], "not explained")

    def test_a_rule_unless_the_same_machine_does_not_hold_on_the_same_machine(self):
        rules = [rule("etc", "the identity of the computer", ["machine-id"], unless="same machine")]
        trees = {"etc": ({"machine-id": entry("s")}, {"machine-id": entry("f")}, {"machine-id": entry("f")})}
        self.assertEqual(tdiff.check(trees, rules, [], {"same machine": False}), [])
        self.assertEqual(tdiff.check(trees, rules, [], {"same machine": True})[0][3], "not explained")

    def test_the_rules_of_the_identity_come_first_when_it_is_kept(self):
        # 7.6, ADR-0065: kept, the identity's files are taken although both systems wrote them
        rules = [rule("etc", "the identity of the computer", ["hostname"], unless="same machine"),
                 rule("etc", "written by both systems", ["*"], when="both")]
        backup = entry("s")
        trees = {"etc": ({"hostname": backup}, {"hostname": entry("f")}, {"hostname": backup})}
        conditions = {"same machine": True, "when": {"both": lambda p: True}}
        self.assertEqual(tdiff.check(trees, rules, [], conditions), [])
        trees["etc"] = ({"hostname": backup}, {"hostname": entry("f")}, {"hostname": entry("f")})
        self.assertEqual(tdiff.check(trees, rules, [], conditions)[0][3], "not explained")

    def test_a_step_of_the_restore_explains_its_attributes_and_lets_a_rule_see_the_backups(self):
        step = {"what": "etc", "below": True, "paths": ["selinux/targeted/active"], "attributes": ["content"],
                "reason": "7.6"}
        rules = [rule("etc", "policy store", ["selinux/targeted/active", "selinux/targeted/active/*"])]
        backup = entry("s")
        trees = {"etc": ({"selinux/targeted/active/x": backup}, {"selinux/targeted/active/x": entry("f")},
                         {"selinux/targeted/active/x": backup})}
        self.assertEqual(tdiff.check(trees, rules, [], {}, [step]), [])
        self.assertEqual(len(tdiff.check(trees, rules, [], {})), 1)
        trees = {"etc": ({"selinux/targeted/active/x": backup}, {}, {"selinux/targeted/active/x": entry("r")})}
        self.assertEqual(tdiff.check(trees, [], [], {}, [step]), [])

    def test_the_steps_name_their_section_and_are_narrow(self):
        for row in tdiff.STEPS:
            with self.subTest(row=row["paths"]):
                self.assertRegex(row["reason"], r"^7\.\d")
                self.assertNotIn("*", "".join(row["paths"]))
                self.assertLessEqual(set(row["attributes"]), {"content", "mode", "owner", "xattrs"})

    def test_every_step_of_the_restore_is_thought_over_for_t_diff(self):
        # the tables of 7.3, 7.4 and 7.7: a step the spec adds must get its line in RESTORE_STEPS first
        with open(os.path.join(helpers.SPEC_DIR, "06-restore.md"), encoding="utf-8") as fh:
            ids = set(re.findall(r"^\| ([ABC]\d) \|", fh.read(), re.M))
        self.assertEqual(ids, set(tdiff.RESTORE_STEPS))
        for row in tdiff.STEPS:
            self.assertIn("steps:", tdiff.RESTORE_STEPS[row["step"]], row["step"])
        named = {k for k, v in tdiff.RESTORE_STEPS.items() if "STEPS" in v or "RELABEL" in v}
        self.assertEqual(named, {row["step"] for row in tdiff.STEPS} | {step for step, _ in tdiff.RELABEL.values()})
        self.assertNotIn("open:", "".join(tdiff.RESTORE_STEPS.values()))

    def test_the_pool_line_added_to_this_systems_fstab_may_give_the_sources_file(self):
        rules = [rule("etc", "install- or machine-bound", ["fstab"])]
        source, fresh, old = entry("with-line"), entry("fresh"), "fstab.before-restore.20261205T022919-0500"
        taken = {"etc": ({"fstab": source}, {"fstab": fresh}, {"fstab": source})}
        self.assertEqual([x[1] for x in tdiff.check(taken, rules, [], {})], ["fstab"])
        noise = [rule("etc", "the old fstab", ["fstab.before-restore.*"])]
        appended = {"etc": ({"fstab": source}, {"fstab": fresh}, {"fstab": source, old: fresh})}
        self.assertEqual(tdiff.check(appended, rules, noise, {}), [])
        other = {"etc": ({"fstab": source}, {"fstab": fresh}, {"fstab": source, old: entry("else")})}
        self.assertEqual([x[1] for x in tdiff.check(other, rules, noise, {})], ["fstab"])

    def test_a_relabel_explains_a_label_alone_and_only_the_policys(self):
        sel = lambda t: 'security.selinux="system_u:object_r:%s:s0"' % t  # noqa: E731
        s, r = entry(xattrs=[sel("flatpak_home_t")]), entry(xattrs=[sel("data_home_t")])
        trees = {"var": ({"x": s}, {}, {"x": r})}
        policy = {"policy label": {("var", "x"): "system_u:object_r:data_home_t:s0"}}
        self.assertEqual(tdiff.check(trees, [], [], policy, relabel=tdiff.RELABEL), [])
        self.assertEqual(len(tdiff.check(trees, [], [], policy)), 1)  # no step relabels
        other = {"policy label": {("var", "x"): "system_u:object_r:var_lib_t:s0"}}
        self.assertEqual(len(tdiff.check(trees, [], [], other, relabel=tdiff.RELABEL)), 1)
        unconfined = entry(xattrs=['security.selinux="unconfined_u:object_r:data_home_t:s0"'])
        trees = {"var": ({"x": s}, {}, {"x": unconfined})}  # restorecon without -F leaves the user of the context
        self.assertEqual(tdiff.check(trees, [], [], policy, relabel=tdiff.RELABEL), [])
        trees = {"var": ({"x": s}, {}, {"x": entry(xattrs=[sel("data_home_t"), 'user.tag="x"'])})}
        self.assertEqual(len(tdiff.check(trees, [], [], policy, relabel=tdiff.RELABEL)), 1)  # not the label alone

    def test_noise_explains_only_its_attributes(self):
        noise = [{"what": "var", "paths": ["log/journal"], "attributes": ["content"], "reason": "r"}]
        trees = {"var": ({"log/journal/a": entry("s")}, {}, {"log/journal/a": entry("r")})}
        self.assertEqual(tdiff.check(trees, [], noise, {}), [])
        trees = {"var": ({"log/journal/a": entry("s")}, {}, {"log/journal/a": entry("s", mode="0600")})}
        self.assertEqual(tdiff.check(trees, [], noise, {})[0][2], ("mode",))

    def test_a_subvolume_left_out_is_explained_whatever_the_restore_put_there(self):
        rules = [rule("subvolume", "/var/home/tester/.cache", ["tester/.cache"], subvolume="home", by="user")]
        trees = {"home": ({"tester/.cache": entry(None, kind="d")}, {},
                          {"tester/.cache": entry(None, mode="0700", kind="d")})}
        self.assertEqual(tdiff.check(trees, rules, [], {}), [])

    def test_a_condition_when_decides_the_path(self):
        cond = tdiff.etc_conditions("M    locale.conf\n", "M    locale.conf\nA    ssh/key\n",
                                    {"locale.conf": entry("s")}, {"locale.conf": entry("f")})
        self.assertTrue(cond["both systems changed it"]("locale.conf"))
        self.assertTrue(cond["only the new system changed it"]("ssh/key"))
        self.assertTrue(cond["the old system did not change it"]("ssh/key"))
        self.assertFalse(cond["the old system did not change it"]("locale.conf"))

    def test_a_rule_is_observed_only_where_the_two_systems_differed(self):
        rules = [rule("var", "a", ["lib/a"]), rule("var", "b", ["lib/b"])]
        trees = {"var": ({"lib/a": entry("s"), "lib/b": entry()}, {"lib/a": entry("f"), "lib/b": entry()}, {})}
        self.assertEqual(tdiff.unobserved(trees, rules, {}), ["b"])

    def test_the_noise_names_its_reason_and_is_narrow(self):
        for row in tdiff.load_noise():
            with self.subTest(row=row["paths"]):
                self.assertTrue(row["reason"])
                self.assertNotIn("*", "".join(row["paths"]))
                self.assertLessEqual(set(row["attributes"]), {"content", "mode", "owner", "xattrs"})
