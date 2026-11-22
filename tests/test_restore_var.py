"""restore_var.py: the decisions of 7.5 for `var` (spec 7.5, T-var, T-ids, E.21). The steps through the command
are in test_restore_system.VarTests."""
import helpers
from smartsnap import restore_var as var

RECORDED = {"sys_vendor": "LENOVO", "board_name": "LNVNB161216", "product_name": "82B5", "product_uuid": None,
            "bluetooth_adapters": ["B4:0E:DE:96:17:65"]}  # machine.json of the development machine (E.2)


class SameMachineTests(helpers.TestCase):
    def test_the_same_dmi_and_bluetooth_adapter(self):
        self.assertTrue(var.same_machine(RECORDED, dict(RECORDED, product_uuid="1234")))  # unknown in the backup

    def test_another_board_or_a_missing_adapter_is_another_machine(self):
        self.assertFalse(var.same_machine(RECORDED, dict(RECORDED, board_name="OTHER")))
        self.assertFalse(var.same_machine(RECORDED, dict(RECORDED, bluetooth_adapters=[])))

    def test_nothing_known_is_not_the_same(self):
        empty = dict.fromkeys(RECORDED)
        self.assertFalse(var.same_machine(empty, empty))


class PathTests(helpers.TestCase):
    def test_never_taken_paths_those_below_and_those_that_hold_them(self):
        """7.5: "never taken, with or without request"."""
        for path in var.NEVER:
            self.assertIsNotNone(var.never_reason(path), path)
        self.assertIn("lib/systemd is never taken", var.never_reason("lib/systemd/coredump"))
        self.assertIn("is never taken", var.never_reason("lib"))
        for path in ("", "..", "../etc", "/etc", "lib/../../etc"):
            self.assertEqual(var.never_reason(path), "not a directory below /var", path)
        for path, _ in var.OFFERED:
            self.assertIsNone(var.never_reason(path), path)

    def test_a_path_is_given_relative_to_var_or_absolute(self):
        for given in ("lib/flatpak", "lib/flatpak/", "/var/lib/flatpak", "var/lib/flatpak"):
            self.assertEqual(var.normalize(given), "lib/flatpak")


class IdMapTests(helpers.TestCase):
    """7.5 "Ownership": a number that names an account in the backup gets the number of that name here."""

    def ids(self):
        return var.IdMap({"uid": {0: "root", 990: "oomd", 991: "gone"}, "gid": {0: "root", 990: "oomd"}},
                         {"uid": {"root": 0, "oomd": 985}, "gid": {"root": 0, "oomd": 990}})

    def test_targets(self):
        ids = self.ids()
        self.assertEqual([ids.target("uid", n) for n in (0, 990, 4711)], [0, 985, 4711])  # 4711: no name, unchanged
        self.assertEqual(ids.target("gid", 990), 990)

    def test_an_account_missing_here_is_lost(self):
        ids = self.ids()
        self.assertEqual(ids.lost("uid", 991), "user gone (991)")
        self.assertIsNone(ids.lost("uid", 990))
        self.assertIsNone(ids.lost("uid", 4711))

    def test_the_plan_lists_only_the_shifted_numbers(self):
        self.assertEqual(self.ids().shifted({("uid", 0): 5, ("uid", 990): 2, ("gid", 990): 2}),
                         ["2 entries of user oomd: 985 here, was 990"])


class PlanTests(helpers.TestCase):
    def plan(self, free):
        dirs = [var.Directory("lib/flatpak", var.TAKE, var.TAKE, 6 << 30, {}),
                var.Directory("usrlocal", var.KEEP, var.TAKE, 1 << 20, {("uid", 991): 1})]
        return var.VarPlan(dirs, [("lib/fprint", "not in the backup")], free,
                           var.IdMap({"uid": {991: "gone"}, "gid": {}}, {"uid": {}, "gid": {}}))

    def test_room_is_counted_for_the_taken_directories_only(self):
        plan = self.plan(free=7 << 30)
        self.assertEqual((plan.needed(), plan.problems()), (6 << 30, []))
        self.assertEqual(self.plan(free=5 << 30).problems(),
                         ["the taken directories need 6.0 GiB and the pool has 5.0 GiB free; leave some out with "
                          "--var-keep DIR or at the question"])

    def test_a_lost_account_stops_only_when_its_directory_is_taken(self):
        plan = self.plan(free=None)
        var.switch(plan.directories[1])
        self.assertEqual(plan.problems(), ["files in the taken directories belong to accounts that do not exist here: "
                                           "user gone (991); create them, or leave those directories out"])
