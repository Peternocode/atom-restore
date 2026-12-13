"""restore_var.py: the decisions of 7.5 for `var` (spec 7.5, T-var, T-ids, E.21). The steps through the command
are at the end of this file (VarTests, on the fresh system of fresh_system.Fresh)."""
import os
import tempfile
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
        for path in ("lib/flatpak", "lib/containers", "usrlocal"):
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
    def plan(self, free, size=6 << 30):
        return var.VarPlan("/disk/var", size, free, [], [], var.IdMap({"uid": {}, "gid": {}}, {"uid": {}, "gid": {}}), {})

    def test_the_room_is_that_of_the_backups_var(self):
        self.assertEqual(self.plan(free=7 << 30).problems(), [])
        self.assertEqual(self.plan(free=5 << 30).problems(),
                         ["the backup's var needs 6.0 GiB and the pool has 5.0 GiB free"])
        self.assertEqual(self.plan(free=None).problems(), [])

    def test_the_rows_are_expanded_in_both_trees(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = tmp.name
        for tree, name in (("a", "lib/NetworkManager/x.lease"), ("b", "lib/NetworkManager/y.lease"),
                           ("a", "lib/chrony/drift")):
            os.makedirs(os.path.dirname(os.path.join(root, tree, name)), exist_ok=True)
            open(os.path.join(root, tree, name), "w").close()
        rows = dict(var.row_paths([os.path.join(root, "a"), os.path.join(root, "b")], same=False))
        self.assertEqual(rows["lib/NetworkManager/x.lease"], "network leases")
        self.assertEqual(rows["lib/NetworkManager/y.lease"], "network leases")
        self.assertEqual(rows["lib/chrony/drift"], "the drift of the clock")
        self.assertNotIn("lib/chrony/drift", dict(var.row_paths([os.path.join(root, "a")], same=True)))
        self.assertNotIn("lib/systemd", rows)  # a path that neither tree has is not a row


# --- B7 through the command (7.5, T-var, T-ids), on the fresh system of fresh_system.Fresh ----------

class VarWorld(RestoreWorld):
    """A restore that goes through to B7 (one `Apply?`, ADR-0132); `IDENTITY` is the answer of the identity of the computer."""
    IDENTITY = "new"
    VAR = DISK + "/bazzite_var/var." + STAMP
    MACHINE = {"sys_vendor": "LENOVO", "board_name": "LNVNB161216", "product_name": "82B5", "product_uuid": None,
               "bluetooth_adapters": ["B4:0E:DE:96:17:65"]}

    def setUp(self):
        super().setUp()
        for path, text in (("lib/flatpak/repo/objects/ab.file", "runtime\n"), ("lib/containers/storage/db.sql", "c\n"),
                           ("usrlocal/bin/hello.sh", "echo hello\n"), ("lib/oomd/state", "s\n"),
                           ("lib/bluetooth/B4:0E:DE:96:17:65/settings", "[General]\n"), ("log/old.log", "old\n"),
                           ("lib/systemd/random-seed", "old seed"), ("lib/NetworkManager/internal-old.lease", "old\n"),
                           ("lib/NetworkManager/secret_key", "old key"), ("lib/NetworkManager/timestamps", "old\n")):
            self.put(self.VAR + "/" + path, text)
        for path, text in (("lib/flatpak/repo/fresh.file", "the fresh system's\n"), ("log/fresh.log", "log\n"),
                           ("lib/systemd/random-seed", "fresh seed"), ("lib/NetworkManager/internal-new.lease", "new\n"),
                           ("lib/NetworkManager/secret_key", "fresh key")):
            self.put(POOL + "/var/" + path, text)
        self.backup(machine=self.MACHINE)
        if self.IDENTITY == "backup":
            self.this_machine()

    def runner(self, **kw):
        return Fresh(self, pool_mounted=True, **kw)

    def restore(self, runner, **kw):
        kw.setdefault("identity", self.IDENTITY)
        return super().restore(runner, **kw)

    def this_machine(self):
        for field in ("sys_vendor", "board_name", "product_name"):
            self.put("/sys/class/dmi/id/" + field, self.MACHINE[field] + "\n")
        self.mkdir("/var/lib/bluetooth/B4:0E:DE:96:17:65")

    def rerun_runner(self):
        """A runner for the run after a crash: the btrfs model starts again, so the subvolumes the crashed run made
        are registered as what they are, the received var and a snapshot of it."""
        runner = self.runner()
        received = POOL + "/_btrbk_snap/var." + STAMP
        runner.subvols[received] = {"id": 390, "uuid": "uuid-390", "received": "recv-of-var", "ro": True, "parent": "-"}
        sv_id = self.state().get("exchange_var", {}).get("new", 400)  # the id the exchange recorded, if it got there
        runner.subvols[POOL + "/var.restored"] = {"id": sv_id, "uuid": "uuid-%d" % sv_id, "received": "-", "ro": False,
                                                  "parent": "uuid-390"}
        return runner

    def var(self, path):
        return self.read(POOL + "/var/" + path)


class KeptIdentityTests(VarWorld):
    """B7 on the computer of the backup, its identity kept (7.4, ADR-0061): the rules of the same machine do not
    hold."""
    IDENTITY = "backup"

    def test_the_pairings_and_the_secret_of_the_backup_come_with_it(self):
        out, _ = self.restore(self.runner(), answers=("y",))
        self.assertEqual(out.code, 0, out)
        self.assertEqual(self.var("lib/bluetooth/B4:0E:DE:96:17:65/settings"), "[General]\n")
        self.assertEqual(self.var("lib/NetworkManager/secret_key"), "old key")
        self.assertNotIn("the pairings of this computer's hardware", out.out)


class VarTests(VarWorld):
    """B7 through the command (7.5, E.21): the backup's var whole, this system's rows, the room, the ids, the
    exchange."""

    def test_the_backups_var_with_this_systems_rows(self):
        out, asked = self.restore(self.runner(), answers=("y",))
        self.assertEqual(out.code, 0, out)
        self.assertEqual(asked, ["Apply?"])
        self.assertRegex(out.out, r"the backup's var, whole \(\d+ B\), except what this system keeps:")
        self.assertIn("the state of systemd: lib/systemd", out.out)
        self.assertIn("network leases: lib/NetworkManager/internal-new.lease, lib/NetworkManager/internal-old.lease",
                      out.out)
        self.assertIn("the pairings of this computer's hardware: lib/bluetooth\n", out.out)
        for path, text in (("lib/flatpak/repo/objects/ab.file", "runtime\n"), ("usrlocal/bin/hello.sh", "echo hello\n"),
                           ("lib/oomd/state", "s\n"), ("log/old.log", "old\n"), ("lib/NetworkManager/timestamps", "old\n"),
                           ("lib/systemd/random-seed", "fresh seed"), ("lib/NetworkManager/secret_key", "fresh key"),
                           ("lib/NetworkManager/internal-new.lease", "new\n")):
            self.assertEqual(self.var(path), text, path)
        for path in ("lib/flatpak/repo/fresh.file", "log/fresh.log", "lib/NetworkManager/internal-old.lease",
                     "lib/bluetooth"):
            self.assertFalse(self.exists(POOL + "/var/" + path), path)
        old = self.state()["exchange_var"]["aside"]
        self.assertEqual(self.read(old + "/lib/flatpak/repo/fresh.file"), "the fresh system's\n")  # nothing deleted
        for step in (restore_var.RECEIVE_STEP, restore_var.COPY_STEP, "B7", "B8"):
            self.assertIn(step, self.state()["steps"])

    def test_a_path_kept_by_the_person(self):
        out, _ = self.restore(self.runner(), answers=("y",), var_keep=["/var/lib/flatpak"])
        self.assertEqual(out.code, 0, out)
        self.assertIn("kept by --var-keep: lib/flatpak", out.out)
        self.assertEqual(self.var("lib/flatpak/repo/fresh.file"), "the fresh system's\n")
        self.assertFalse(self.exists(POOL + "/var/lib/flatpak/repo/objects/ab.file"))
        self.assertEqual(self.state()["var_switches"], {"lib/flatpak": "keep"})
        self.assertIn("lib/flatpak", self.state()["steps"][restore_var.COPY_STEP]["kept"])

    def test_paths_that_cannot_be_kept_are_refused(self):
        for keep, message in ((["lib/systemd"], "this system's is kept anyway, by a rule of the list"),
                              (["../etc"], "not a directory below /var"),
                              (["lib/nothing"], "neither the backup's var nor this one has it")):
            out, _ = self.restore(self.runner(), answers=("y",), var_keep=keep)
            self.assertIsInstance(out.code, errors.PreconditionError, keep)
            self.assertIn(message, str(out.code))
        self.assertFalse(self.exists(POOL + "/var.restored"))

    def test_a_read_only_copy_of_var_stops_before_the_exchange(self):
        """The check of the copy of B7: `var.restored` is a writable snapshot of the received var."""
        runner = self.runner()
        runner.readonly_snapshots.add(POOL + "/var.restored")
        out, _ = self.restore(runner, answers=("y",))
        self.assertIsInstance(out.code, errors.VerificationError)
        self.assertNotIn(restore_var.COPY_STEP, self.state()["steps"])
        self.assertNotIn("exchange_var", self.state())  # the live var is untouched

    def test_a_row_that_differs_from_this_system_stops_before_the_exchange(self):
        runner = self.runner()
        runner.short_copies.add(POOL + "/var.restored/lib/systemd")
        out, _ = self.restore(runner, answers=("y",))
        self.assertIsInstance(out.code, errors.VerificationError)
        self.assertNotIn("exchange_var", self.state())
        self.assertIn("lib/systemd differs from this system's: only in the original:", str(out.code))  # what and where

    def test_too_little_room_stops_before_anything_is_received(self):
        with mock.patch.object(restore_var, "fs_usage", return_value={"free_bytes": 10}):
            out, _ = self.restore(self.runner(), answers=("y",))
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("the backup's var needs", str(out.code))
        self.assertIn("and the pool has 10 B free", str(out.code))
        self.assertNotIn(restore_var.RECEIVE_STEP, self.state()["steps"])

    def test_a_shifted_system_id_is_remapped_by_name(self):
        """T-ids: `oomd` is 990 in the backup and 985 here; its files get 985, other numbers stay."""
        self.backup(machine=self.MACHINE, passwd="oomd:x:990:990::/:/sbin/nologin\n", group="oomd:x:990:\n")
        self.put("/usr/lib/passwd", "oomd:x:985:985::/:/sbin/nologin\n")
        self.put("/usr/lib/group", "oomd:x:985:\n")
        runner = self.runner()
        runner.owners.update({self.VAR + "/lib/oomd": (990, 990), self.VAR + "/lib/oomd/state": (990, 4711)})
        out, _ = self.restore(runner, answers=("y",))
        self.assertEqual(out.code, 0, out)
        self.assertIn("2 entries of user oomd: 985 here, was 990", out.out)
        self.assertIn("1 entries of group oomd: 985 here, was 990", out.out)
        restored = POOL + "/var.restored/lib/oomd"
        self.assertEqual((runner.owners[restored], runner.owners[restored + "/state"]), ((985, 985), (985, 4711)))
        self.assertEqual(self.state()["steps"][restore_var.COPY_STEP]["remapped"], 2)

    def test_an_account_missing_here_keeps_its_number(self):
        """An account of the old image that the new one lacks: its entries keep their numbers, and the plan says so."""
        self.backup(machine=self.MACHINE, passwd="oomd:x:990:990::/:/sbin/nologin\n", group="")
        runner = self.runner()
        runner.owners[self.VAR + "/lib/oomd/state"] = (990, 0)
        out, _ = self.restore(runner, answers=("y",))
        self.assertEqual(out.code, 0, out)
        self.assertIn("entries of accounts that do not exist here keep their numbers: user oomd (990)", out.out)
        self.assertEqual(runner.owners[POOL + "/var.restored/lib/oomd/state"], (990, 0))

    def test_a_crash_in_the_copy_is_repaired_by_the_rerun(self):
        out, _ = self.restore(self.runner(fail=["cp", "-a", "--reflink=auto"]), answers=("y",))
        self.assertIsInstance(out.code, errors.Failure)
        self.assertTrue(self.exists(POOL + "/var.restored"))
        out, asked = self.restore(self.rerun_runner(), answers=())
        self.assertEqual(out.code, 0, out)
        self.assertEqual(asked, [])  # confirmed before the receive, with `Apply?` (ADR-0132)
        self.assertEqual(self.var("lib/systemd/random-seed"), "fresh seed")

    def test_after_the_copy_only_the_exchange_is_left(self):
        out, _ = self.restore(self.runner(fail=["mv", "-T", "--exchange", POOL + "/var.restored"]), answers=("y",))
        self.assertIsInstance(out.code, errors.Failure)
        self.assertIn(restore_var.COPY_STEP, self.state()["steps"])
        runner = self.rerun_runner()
        out, asked = self.restore(runner, answers=())
        self.assertEqual(out.code, 0, out)
        self.assertEqual(asked, [])
        self.assertNotIn(["cp", "-a"], [c[:2] for c, _ in runner.calls])
        self.assertNotIn(["du", "-sb"], [c[:2] for c, _ in runner.calls])  # nothing is measured again
        self.assertEqual(self.var("usrlocal/bin/hello.sh"), "echo hello\n")

    def test_a_dry_run_shows_the_plan_and_changes_nothing(self):
        out, _ = self.restore(self.runner(fail=["du", "-sb", self.VAR]))  # a state with B7 not begun
        self.assertIsInstance(out.code, errors.Failure)
        runner = self.runner(dry_run=True)
        out, asked = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertEqual(asked, [])
        self.assertIn("B7.receive  receive " + self.VAR, out.out)
        self.assertFalse(self.exists(POOL + "/var.restored"))
        self.assertEqual(runner.mutating_calls(), [])
