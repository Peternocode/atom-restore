"""restore_var.py: the decisions of 7.5 for `var` (spec 7.5, T-var, T-ids, E.21). The steps through the command
are at the end of this file (VarTests, on the fresh system of fresh_system.Fresh)."""
from unittest import mock

import helpers
from fresh_system import RESTORE_DISK as DISK
from fresh_system import RESTORE_STAMP as STAMP
from fresh_system import Fresh, RestoreWorld

from smartsnap import errors, restore_var
from smartsnap import restore_var as var

POOL = helpers.POOL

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


class IdentityItemTests(helpers.TestCase):
    """The item of the identity (ADR-0061): what the default rests on, and the switch."""

    def test_the_evidence_names_each_field_known_on_both_and_the_adapters(self):
        here = dict(RECORDED, board_name="OTHER", bluetooth_adapters=[])
        self.assertEqual(var.same_machine_evidence(RECORDED, here),
                         ["sys_vendor: the same", "board_name: OTHER here, LNVNB161216 in the backup",
                          "product_name: the same", "Bluetooth adapters of the backup: missing here: B4:0E:DE:96:17:65"])
        empty = dict.fromkeys(RECORDED)
        self.assertEqual(var.same_machine_evidence(empty, empty), ["no DMI field is known on both systems"])

    def test_the_answer_decides_the_same_machine_and_switches(self):
        item = var.Identity(var.KEEP_IDENTITY, [])
        self.assertTrue(item.same_machine)
        item.switch()
        self.assertEqual((item.answer, item.same_machine), (var.NEW_IDENTITY, False))
        self.assertEqual(var.Identity(var.KEEP_IDENTITY, [], "new").answer, "new")


class PathTests(helpers.TestCase):
    def test_never_taken_paths_those_below_and_those_that_hold_them(self):
        """7.5: "never taken, with or without request"."""
        for path in var.var_never(False):
            self.assertIsNotNone(var.never_reason(path), path)
        self.assertIn("lib/chrony/drift is never taken", var.never_reason("lib/chrony"))  # another computer
        self.assertIsNone(var.never_reason("lib/chrony", same=True))  # the identity kept (ADR-0061)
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


# --- B7 through the command (7.5, T-var, T-ids), on the fresh system of fresh_system.Fresh ----------

class VarWorld(RestoreWorld):
    """A restore stopped at the template of B7; `IDENTITY` is the answer of the identity of the computer."""
    IDENTITY = "new"
    VAR = DISK + "/bazzite_var/var." + STAMP
    MACHINE = {"sys_vendor": "LENOVO", "board_name": "LNVNB161216", "product_name": "82B5", "product_uuid": None,
               "bluetooth_adapters": ["B4:0E:DE:96:17:65"]}
    DEFAULT = ["lib/containers", "lib/flatpak", "usrlocal"]

    def setUp(self):
        super().setUp()
        self.put(self.VAR + "/lib/flatpak/repo/objects/ab.file", "runtime\n")
        self.put(self.VAR + "/lib/containers/storage/db.sql", "containers\n")
        self.put(self.VAR + "/usrlocal/bin/hello.sh", "echo hello\n")
        self.put(self.VAR + "/lib/bluetooth/B4:0E:DE:96:17:65/settings", "[General]\n")
        self.put(self.VAR + "/lib/systemd/random-seed", "seed")
        self.put(self.VAR + "/lib/oomd/state", "s\n")
        self.put(POOL + "/var/lib/flatpak/repo/fresh.file", "the fresh system's\n")
        self.put(POOL + "/var/log/fresh.log", "log\n")
        self.backup(machine=self.MACHINE)
        if self.IDENTITY == "backup":
            self.this_machine()
        # the pool, phase B; B7: n, no number, stop
        out, asked = self.restore(self.runner(), answers=("y", "y", "n", ""), identity=self.IDENTITY)
        self.assertIsInstance(out.code, errors.Declined, out)
        offered = len(self.DEFAULT) + (self.IDENTITY == "backup")  # lib/bluetooth on the same machine
        self.assertEqual(asked[-3:], ["Take these?", "Numbers to switch (1-%d), an empty line ends:" % offered, "Apply?"])

    def runner(self, **kw):
        return Fresh(self, pool_mounted=True, **kw)

    def this_machine(self):
        for field in ("sys_vendor", "board_name", "product_name"):
            self.put("/sys/class/dmi/id/" + field, self.MACHINE[field] + "\n")
        self.mkdir("/var/lib/bluetooth/B4:0E:DE:96:17:65")

    def rerun_runner(self):
        """A runner for the run after a crash: the btrfs model starts again, so the subvolume the crashed run made
        is registered as what it is, a snapshot of `var`."""
        runner = self.runner()
        sv_id = self.state().get("exchange_var", {}).get("new", 400)  # the id the exchange recorded, if it got there
        runner.subvols[POOL + "/var.restored"] = {"id": sv_id, "uuid": "uuid-%d" % sv_id, "received": "-", "ro": False,
                                                  "parent": runner.subvols[POOL + "/var"]["uuid"]}
        return runner

    def taken(self):
        return sorted(self.state()["steps"][restore_var.COPY_STEP]["taken"])


class KeptIdentityTests(VarWorld):
    """B7 on the computer of the backup, its identity kept (7.4, ADR-0061)."""
    IDENTITY = "backup"

    def test_with_the_identity_kept_bluetooth_is_offered(self):
        out, _ = self.restore(self.runner(), answers=("",))
        self.assertEqual(out.code, 0, out)
        self.assertEqual(self.taken(), ["lib/bluetooth", "lib/containers", "lib/flatpak", "usrlocal"])
        self.assertIn("not offered: lib/fprint (not in the backup)", out.out)


class VarTests(VarWorld):
    """B7 through the command (7.5, E.21): taken by default, the template, the room, the ids, the exchange."""

    def test_every_offered_directory_is_taken_by_default_and_var_exchanged(self):
        out, asked = self.restore(self.runner(), answers=("",))
        self.assertEqual(out.code, 0, out)
        self.assertEqual(asked, ["Take these?", "Reboot now?"])
        self.assertRegex(out.out, r"1 take  lib/flatpak +\d+ KiB  \(step C2 then installs nothing from the list\)")
        self.assertIn("not offered: lib/bluetooth (this computer has an identity of its own)", out.out)
        self.assertIn("not offered: lib/fprint (not in the backup)", out.out)
        # what the fresh system lacks and the plan does not offer is named, not taken (lib/systemd: never)
        self.assertIn("only in the backup, not offered: lib/oomd (--var-take DIR takes one)", out.out)
        self.assertEqual(self.taken(), self.DEFAULT)
        self.assertEqual(self.read(POOL + "/var/lib/flatpak/repo/objects/ab.file"), "runtime\n")
        self.assertFalse(self.exists(POOL + "/var/lib/flatpak/repo/fresh.file"))  # the directory is replaced
        self.assertEqual(self.read(POOL + "/var/usrlocal/bin/hello.sh"), "echo hello\n")
        self.assertEqual(self.read(POOL + "/var/log/fresh.log"), "log\n")  # the rest of var is the fresh one
        self.assertFalse(self.exists(POOL + "/var/lib/systemd"))  # never taken
        old = self.state()["exchange_var"]["aside"]
        self.assertEqual(self.read(old + "/lib/flatpak/repo/fresh.file"), "the fresh system's\n")  # nothing deleted
        self.assertIn("B7", self.state()["steps"])
        self.assertIn("B8", self.state()["steps"])

    def test_a_directory_the_fresh_system_has_is_not_named(self):
        self.put(POOL + "/var/lib/oomd/fresh", "the fresh system's own\n")
        out, _ = self.restore(self.runner(), answers=("",))
        self.assertEqual(out.code, 0, out)
        self.assertNotIn("only in the backup", out.out)

    def test_a_read_only_copy_of_var_stops_before_the_exchange(self):
        """The check of the copy of B7: `var.restored` is a writable snapshot of the live `var`."""
        runner = self.runner()
        runner.readonly_snapshots.add(POOL + "/var.restored")
        out, _ = self.restore(runner, answers=("",))
        self.assertIsInstance(out.code, errors.VerificationError)
        self.assertNotIn(restore_var.COPY_STEP, self.state()["steps"])
        self.assertNotIn("exchange_var", self.state())  # the live var is untouched

    def test_a_copy_that_differs_from_the_backup_stops_before_the_exchange(self):
        """The check of the copy of B7 compares each taken directory with the backup's."""
        runner = self.runner()
        runner.short_copies.add(POOL + "/var.restored/lib/containers")
        out, _ = self.restore(runner, answers=("",))
        self.assertIsInstance(out.code, errors.VerificationError)
        self.assertNotIn("exchange_var", self.state())

    def test_flags_leave_one_out_and_add_one(self):
        out, _ = self.restore(self.runner(), answers=("",), var_keep=["/var/lib/flatpak"], var_take=["lib/oomd/"])
        self.assertEqual(out.code, 0, out)
        self.assertRegex(out.out, r"1 keep  lib/flatpak +\d+ KiB  \(switched\)")
        self.assertRegex(out.out, r"4 take  lib/oomd +\d+ KiB  \(added with --var-take\)")
        self.assertNotIn("only in the backup", out.out)
        self.assertEqual(self.taken(), ["lib/containers", "lib/oomd", "usrlocal"])
        self.assertEqual(self.read(POOL + "/var/lib/flatpak/repo/fresh.file"), "the fresh system's\n")
        self.assertEqual(self.state()["var_switches"], {"lib/flatpak": "keep", "lib/oomd": "take"})

    def test_paths_that_cannot_be_taken_are_refused(self):
        for take, keep, message in ((["lib/systemd"], None, "lib/systemd is never taken"),
                                    (["lib"], None, "lib/rpm-ostree is never taken"),
                                    (["../etc"], None, "not a directory below /var"),
                                    (["lib/nothing"], None, "not a directory in the backup's var"),
                                    (None, ["lib/fprint"], "these are not in it: lib/fprint")):
            out, _ = self.restore(self.runner(), answers=("",), var_take=take, var_keep=keep)
            self.assertIsInstance(out.code, errors.PreconditionError, take)
            self.assertIn(message, str(out.code))
        self.assertFalse(self.exists(POOL + "/var.restored"))

    def test_nothing_taken_skips_b7_and_leaves_var_as_installed(self):
        out, _ = self.restore(self.runner(), answers=("n", "1 2 3", "", "y"))
        self.assertEqual(out.code, 0, out)
        self.assertIn("Step B7: nothing is taken from var; it stays as installed.", out.out)
        self.assertEqual(self.state()["steps"]["B7"]["skipped"], "nothing taken from var")
        self.assertFalse(self.exists(POOL + "/var.restored"))
        self.assertNotIn("exchange_var", self.state())

    def test_too_little_room_stops_before_anything_is_copied(self):
        with mock.patch.object(restore_var, "fs_usage", return_value={"free_bytes": 10}):
            out, _ = self.restore(self.runner(), answers=("",))
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("and the pool has 0 KiB free", str(out.code))
        self.assertIn("stops: the taken directories need", out.out)
        self.assertFalse(self.exists(POOL + "/var.restored"))
        self.assertNotIn("var_switches", self.state())

    def test_a_shifted_system_id_is_remapped_by_name(self):
        """T-ids: `oomd` is 990 in the backup and 985 here; its files get 985, other numbers stay."""
        self.backup(machine=self.MACHINE, passwd="oomd:x:990:990::/:/sbin/nologin\n", group="oomd:x:990:\n")
        self.put("/usr/lib/passwd", "oomd:x:985:985::/:/sbin/nologin\n")
        self.put("/usr/lib/group", "oomd:x:985:\n")
        runner = self.runner()
        runner.owners.update({self.VAR + "/lib/oomd": (990, 990), self.VAR + "/lib/oomd/state": (990, 4711)})
        out, _ = self.restore(runner, answers=("",), var_take=["lib/oomd"])
        self.assertEqual(out.code, 0, out)
        self.assertIn("2 entries of user oomd: 985 here, was 990", out.out)
        self.assertIn("1 entries of group oomd: 985 here, was 990", out.out)
        restored = POOL + "/var.restored/lib/oomd"
        self.assertEqual((runner.owners[restored], runner.owners[restored + "/state"]), ((985, 985), (985, 4711)))
        self.assertEqual(self.state()["steps"][restore_var.COPY_STEP]["remapped"], 2)

    def test_an_account_missing_here_stops(self):
        self.backup(machine=self.MACHINE, passwd="oomd:x:990:990::/:/sbin/nologin\n", group="")
        runner = self.runner()
        runner.owners[self.VAR + "/lib/oomd/state"] = (990, 0)
        out, _ = self.restore(runner, answers=("",), var_take=["lib/oomd"])
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("accounts that do not exist here: user oomd (990)", str(out.code))
        self.assertFalse(self.exists(POOL + "/var.restored"))

    def test_a_crash_in_the_copy_is_repaired_by_the_rerun(self):
        out, _ = self.restore(self.runner(fail=["cp", "-a", "--reflink=auto"]), answers=("",))
        self.assertIsInstance(out.code, errors.Failure)
        self.assertTrue(self.exists(POOL + "/var.restored"))
        out, asked = self.restore(self.rerun_runner(), answers=("y",))
        self.assertEqual(out.code, 0, out)
        self.assertEqual(asked, ["Apply?", "Reboot now?"])  # the answers were confirmed before the crash
        self.assertEqual(self.taken(), self.DEFAULT)

    def test_after_the_copy_only_the_exchange_is_left(self):
        out, _ = self.restore(self.runner(fail=["mv", "-T", "--exchange"]), answers=("",))
        self.assertIsInstance(out.code, errors.Failure)
        self.assertIn(restore_var.COPY_STEP, self.state()["steps"])
        runner = self.rerun_runner()
        out, asked = self.restore(runner, answers=())
        self.assertEqual(out.code, 0, out)
        self.assertEqual(asked, ["Reboot now?"])
        self.assertNotIn(["cp", "-a"], [c[:2] for c, _ in runner.calls])
        self.assertEqual(self.read(POOL + "/var/usrlocal/bin/hello.sh"), "echo hello\n")

    def test_a_dry_run_shows_the_plan_and_changes_nothing(self):
        runner = self.runner(dry_run=True)
        out, asked = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertEqual(asked, [])
        self.assertIn("B7.copy  copy from the backup into var.restored", out.out)
        self.assertFalse(self.exists(POOL + "/var.restored"))
        self.assertEqual(runner.mutating_calls(), [])
