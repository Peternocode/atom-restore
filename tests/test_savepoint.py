import json
import os
import unittest

import helpers
from helpers import POOL, FakeRunner, FakeStdin, World, capture_rules, put_recorded_machine
from smartsnap import cli, config, errors

CONF = "/etc/atom-restore/btrbk.conf"
SNAPS = POOL + "/_btrbk_snap"
LABELS = "/var/lib/atom-restore/savepoints.json"
MANIFESTS = "/var/lib/atom-restore/manifests"
STATE = "/var/lib/atom-restore/state.json"
LUKS = "0e1c2d3f-4a5b-6c7d-8e9f-a0b1c2d3e4f5"
DISK_A = config.Target(LUKS, "1f2e3d4c-5b6a-7988-97a6-b5c4d3e2f101", "disk-a")
# `btrfs filesystem du -s --raw`, in the layout of the btrfs-progs documentation (not yet recorded on the host)
DU = "     Total   Exclusive  Set shared  Filename\n 1000000000  536870912   463129088  %s\n"


def lsblk(*uuids):
    return json.dumps({"blockdevices": [{"name": "sdb2", "path": "/dev/sdb2", "uuid": u, "fstype": "crypto_LUKS"}
                                        for u in uuids]})


class Snapshotting(FakeRunner):
    """`btrbk snapshot savepoint` makes the savepoint directories, as btrbk would (one timestamp for all)."""

    def __init__(self, world, stamp, *args, **kwargs):
        manifest_rc = kwargs.pop("manifest_rc", 0)
        super().__init__(*args, **kwargs)
        self.world, self.stamp, self.manifest_rc = world, stamp, manifest_rc

    def _spawn(self, argv, *, input, text, timeout):
        if argv[:1] == ["btrbk"] and argv[-3:] == ["--preserve", "snapshot", "savepoint"] and self.stamp:
            for sv in ("home", "var"):
                self.world.mkdir("%s/%s-savepoint.%s" % (SNAPS, sv, self.stamp))
        if argv[:2] == ["sh", "-c"] and self.manifest_rc == 0:  # the shell's redirection writes the file
            with open(argv[-1], "w") as fh:  # a path of the host, as the shell is given it
                fh.write("## atom-restore manifest 1\n")
        return super()._spawn(argv, input=input, text=text, timeout=timeout)


class SavepointWorld(World):
    def setUp(self):
        super().setUp()
        put_recorded_machine(self)
        self.put(CONF, "# generated\n")
        self.mkdir(SNAPS + "/home.20261120T0900")  # a mirror snapshot: not a savepoint

    def runner(self, stamp="20261120T1200", connected=(), du=None, dry=False, manifest_rc=0):
        rules = capture_rules() + [
            (["sh", "-c"], manifest_rc, "", "find: ‘./x’: Permission denied\n" if manifest_rc else ""),
            (["btrbk", "-c"], 0, "", ""),
            (["btrfs", "filesystem", "du"], *(du or (0, DU % "x", ""))),
            (["btrfs", "subvolume", "delete"], 0, "", ""),
            (["lsblk"], 0, lsblk(*connected), ""),
        ]
        return Snapshotting(self, stamp, rules, dry_run=dry, manifest_rc=manifest_rc)

    def cmd(self, argv, runner=None, answer=None):
        runner = runner or self.runner()
        args = cli.build_parser().parse_args(argv)
        ctx = self.make_ctx(runner, config.Config(user="pedro", targets=[DISK_A]))
        stdin = FakeStdin(True, answer) if answer is not None else None
        result = helpers.call(args.handler, ctx, args, stdin=stdin)
        return result, runner

    def savepoint(self, stamp, label=None):
        for sv in ("home", "var"):
            self.mkdir("%s/%s-savepoint.%s" % (SNAPS, sv, stamp))
        if label:
            labels = json.loads(self.read(LABELS)) if self.exists(LABELS) else {"format": 2, "savepoints": {}}
            labels["savepoints"][stamp] = label
            self.put(LABELS, json.dumps(labels))

    def disk_state(self, **entry):
        self.put(STATE, json.dumps({"format": 2, "local": {}, "targets": {LUKS: entry}}))

    def entry(self):
        return json.loads(self.read(STATE))["targets"][LUKS]


class CreateTests(SavepointWorld):
    def test_capture_then_btrbk_snapshot_of_the_savepoint_group(self):
        result, runner = self.cmd(["savepoint", "create", "before the cleanup"])
        self.assertEqual(result.code, 0)
        names = [c[0] for c, _ in runner.calls]
        self.assertLess(names.index("tar"), names.index("btrbk"))  # the bundle goes into the savepoint (5.4)
        self.assertEqual([c for c in runner.mutating_calls() if c[0] == "btrbk"],
                         [["btrbk", "-c", CONF, "--preserve", "snapshot", "savepoint"]])  # E.18: targets not read
        self.assertIn('savepoint 20261120T1200 "before the cleanup" taken', result.out)
        self.assertIn("atom-restore savepoint remove 20261120T1200", result.out)

    def test_the_manifest_of_home_is_made_from_the_savepoint_by_the_recipe(self):
        result, runner = self.cmd(["savepoint", "create"])
        self.assertEqual(result.code, 0, result)
        [call] = [c for c in runner.mutating_calls() if c[0] == "sh"]
        self.assertEqual(call[-2:], [self.path(SNAPS + "/home-savepoint.20261120T1200"),
                                     self.path(MANIFESTS + "/home-savepoint.20261120T1200.txt.part")])
        self.assertIn("sha256sum", call[-3])  # the recipe itself, the bytes put on the disk (ADR-0088)
        self.assertLess([c[0] for c, _ in runner.calls].index("btrbk"), [c[0] for c, _ in runner.calls].index("sh"))
        self.assertEqual(os.listdir(self.path(MANIFESTS)), ["home-savepoint.20261120T1200.txt"])

    def test_a_manifest_that_fails_leaves_no_file_and_says_why(self):
        result, _ = self.cmd(["savepoint", "create"], self.runner(manifest_rc=1))
        self.assertIsInstance(result.code, errors.Failure)
        self.assertIn("Permission denied", str(result.code))
        self.assertEqual(os.listdir(self.path(MANIFESTS)), [])

    def test_the_label_is_kept_outside_the_name(self):
        self.cmd(["savepoint", "create", "before the cleanup"])
        self.assertEqual(json.loads(self.read(LABELS)), {"format": 2, "savepoints": {"20261120T1200": "before the cleanup"}})

    def test_without_a_label_no_label_file_is_written(self):
        result, _ = self.cmd(["savepoint", "create"])
        self.assertEqual(result.code, 0)
        self.assertFalse(self.exists(LABELS))

    def test_a_label_of_more_than_one_line_is_refused_before_anything_runs(self):
        result, runner = self.cmd(["savepoint", "create", "a\nb"])
        self.assertIsInstance(result.code, errors.Failure)
        self.assertFalse(runner.calls)

    def test_btrbk_that_takes_nothing_is_a_verification_error(self):
        result, _ = self.cmd(["savepoint", "create", "x"], self.runner(stamp=None))
        self.assertIsInstance(result.code, errors.VerificationError)
        self.assertFalse(self.exists(LABELS))

    def test_dry_run_changes_nothing(self):
        result, runner = self.cmd(["savepoint", "create", "--dry-run", "x"], self.runner(dry=True))
        self.assertEqual(result.code, 0)
        self.assertFalse(runner.calls)
        self.assertIn("btrbk -c %s --preserve snapshot savepoint" % CONF, result.out)

    def test_profile_waits_for_the_lock(self):
        args = cli.build_parser().parse_args(["savepoint", "create"])
        self.assertEqual((args.profile["lock"], args.profile["lock_wait"]), (True, 600))  # Q16, 5.9


class ListTests(SavepointWorld):
    def test_where_each_savepoint_is_and_its_label(self):
        self.savepoint("20261118T0800", "before the update")
        self.savepoint("20261119T2100")
        self.disk_state(savepoints=["20261118T0800", "20261101T1000"])  # one that is only on the disk any more
        result, _ = self.cmd(["savepoint", "list"])
        lines = result.out.splitlines()
        self.assertEqual(lines[0].split(), ["NAME", "DATE", "WHERE", "LABEL"])
        self.assertEqual(len(lines), 4)
        self.assertRegex(lines[1], r"^20261101T1000 +- +disk-a")
        self.assertRegex(lines[2], r"^20261118T0800 +2026-11-18 08:00 +this machine, disk-a +before the update$")
        self.assertRegex(lines[3], r"^20261119T2100 +2026-11-19 21:00 +this machine$")

    def test_a_long_where_does_not_push_the_label_out_of_its_column(self):
        # seen on the host: "this machine, disk-dc7b0513" is wider than a fixed column
        self.savepoint("20261120T2224", "x")
        self.disk_state(savepoints=["20261120T2224"])
        lines = self.cmd(["savepoint", "list"])[0].out.splitlines()
        self.assertEqual(lines[0].index("LABEL"), lines[1].index(" x") + 1)

    def test_mirror_snapshots_are_not_savepoints(self):
        result, _ = self.cmd(["savepoint", "list"])
        self.assertIn("no savepoints", result.out)


class RemoveTests(SavepointWorld):
    def test_shows_the_label_and_what_it_frees_then_deletes_here_and_records_for_the_disk(self):
        self.savepoint("20261118T0800", "before the update")
        self.disk_state(savepoints=["20261118T0800"])
        result, runner = self.cmd(["savepoint", "remove", "20261118T0800"], answer="yes\n")
        self.assertEqual(result.code, 0)
        self.assertIn('savepoint 20261118T0800 "before the update"', result.out)
        self.assertIn("removing it frees 1.0 GiB here", result.out)  # 2 x 512 MiB exclusive
        self.assertIn("on the backup disk disk-a: removed at its next send", result.out)
        self.assertEqual([c for c in runner.mutating_calls()], [
            ["btrfs", "subvolume", "delete", SNAPS + "/home-savepoint.20261118T0800"],
            ["btrfs", "subvolume", "delete", SNAPS + "/var-savepoint.20261118T0800"]])
        self.assertEqual(self.entry()["savepoints_to_remove"], ["20261118T0800"])
        self.assertEqual(json.loads(self.read(LABELS))["savepoints"], {})

    def test_the_manifest_goes_with_its_savepoint(self):
        self.savepoint("20261118T0800")
        self.put(MANIFESTS + "/home-savepoint.20261118T0800.txt", "x")
        self.put(MANIFESTS + "/home-savepoint.20261119T0800.txt", "y")
        result, _ = self.cmd(["savepoint", "remove", "20261118T0800"], answer="yes\n")
        self.assertEqual(result.code, 0, result)
        self.assertEqual(os.listdir(self.path(MANIFESTS)), ["home-savepoint.20261119T0800.txt"])

    def test_no_means_nothing_is_changed(self):
        self.savepoint("20261118T0800")
        result, runner = self.cmd(["savepoint", "remove", "20261118T0800"], answer="n\n")
        self.assertIsInstance(result.code, errors.Declined)
        self.assertFalse(runner.mutating_calls())
        self.assertFalse(self.exists(STATE))

    def test_without_a_terminal_nothing_is_removed(self):
        # deliberately no --yes (section 8): the one command that deletes a subvolume asks a person
        self.savepoint("20261118T0800")
        result, runner = self.cmd(["savepoint", "remove", "20261118T0800"])
        self.assertIsInstance(result.code, errors.Declined)
        self.assertFalse(runner.mutating_calls())
        with self.assertRaises(SystemExit):
            helpers.call(cli.build_parser().parse_args, ["savepoint", "remove", "--yes", "x"])

    def test_an_unknown_name_is_refused(self):
        result, runner = self.cmd(["savepoint", "remove", "20261118T0800"])
        self.assertIsInstance(result.code, errors.Failure)
        self.assertIn("savepoint list", str(result.code))
        self.assertFalse(runner.mutating_calls())

    def test_without_a_name_the_savepoints_are_listed_with_the_command_to_type(self):
        self.savepoint("20261118T0800", "before the update")
        result, runner = self.cmd(["savepoint", "remove"])
        self.assertIsInstance(result.code, errors.UsageError)
        self.assertIn("20261118T0800", str(result.code))
        self.assertTrue(str(result.code).endswith("for example: sudo atom-restore savepoint remove 20261118T0800"))
        self.assertFalse(runner.mutating_calls())

    def test_without_a_name_and_without_savepoints_it_says_so(self):
        result, _ = self.cmd(["savepoint", "remove"])
        self.assertIsInstance(result.code, errors.UsageError)
        self.assertIn("there are no savepoints", str(result.code))

    def test_a_line_pasted_from_list_is_answered_with_a_suggestion_and_removes_nothing(self):
        # seen on the host: `savepoint remove savepoint 20261123T0942 "drill-2026-11-23"`, copied from `list`
        self.savepoint("20261118T0800", "drill")
        result, runner = self.cmd(["savepoint", "remove", "savepoint", "20261118T0800", "drill"], answer="yes\n")
        self.assertIsInstance(result.code, errors.UsageError)
        self.assertTrue(str(result.code).endswith("did you mean: sudo atom-restore savepoint remove 20261118T0800"))
        self.assertFalse(runner.mutating_calls())

    def test_a_label_that_only_one_savepoint_has_names_it(self):
        self.savepoint("20261118T0800", "before the update")
        self.savepoint("20261119T0800", "other")
        result, runner = self.cmd(["savepoint", "remove", "before the update"], answer="yes\n")
        self.assertEqual(result.code, 0)
        self.assertEqual([c[-1] for c in runner.mutating_calls()],
                         [SNAPS + "/home-savepoint.20261118T0800", SNAPS + "/var-savepoint.20261118T0800"])

    def test_a_label_of_several_savepoints_is_refused_with_their_names(self):
        self.savepoint("20261118T0800", "drill")
        self.savepoint("20261119T0800", "drill")
        result, runner = self.cmd(["savepoint", "remove", "drill"], answer="yes\n")
        self.assertIsInstance(result.code, errors.UsageError)
        self.assertIn("2 savepoints have the label drill", str(result.code))
        self.assertIn("20261118T0800", str(result.code))
        self.assertIn("20261119T0800", str(result.code))
        self.assertFalse(runner.mutating_calls())

    def test_a_name_wins_over_a_label_that_looks_like_one(self):
        self.savepoint("20261118T0800")
        self.savepoint("20261119T0800", "20261118T0800")
        result, runner = self.cmd(["savepoint", "remove", "20261118T0800"], answer="yes\n")
        self.assertEqual(result.code, 0)
        self.assertIn(SNAPS + "/home-savepoint.20261118T0800", runner.mutating_calls()[0])

    def test_confirm_with_the_same_savepoint_removes_it_without_a_terminal(self):
        for confirm in ("20261118T0800", "before the update"):
            self.savepoint("20261118T0800", "before the update")
            result, runner = self.cmd(["savepoint", "remove", "20261118T0800", "--confirm", confirm])
            self.assertEqual(result.code, 0, confirm)
            self.assertEqual(len(runner.mutating_calls()), 2, confirm)

    def test_confirm_with_another_name_changes_nothing(self):
        self.savepoint("20261118T0800")
        self.savepoint("20261119T0800")
        result, runner = self.cmd(["savepoint", "remove", "20261118T0800", "--confirm", "20261119T0800"])
        self.assertIsInstance(result.code, errors.UsageError)
        self.assertIn("does not name the savepoint 20261118T0800", str(result.code))
        self.assertFalse(runner.mutating_calls())

    def test_without_a_terminal_the_message_names_confirm(self):
        self.savepoint("20261118T0800")
        result, _ = self.cmd(["savepoint", "remove", "20261118T0800"])
        self.assertIn("pass --confirm 20261118T0800", str(result.code))

    def test_one_only_on_the_disk_is_recorded_for_the_disk(self):
        self.disk_state(savepoints=["20261101T1000"])
        result, runner = self.cmd(["savepoint", "remove", "20261101T1000"], answer="yes\n")
        self.assertEqual(result.code, 0)
        self.assertFalse(runner.mutating_calls())
        self.assertEqual(self.entry()["savepoints_to_remove"], ["20261101T1000"])

    def test_a_connected_disk_is_named_with_the_command_that_removes_its_copy(self):
        self.savepoint("20261118T0800")
        result, _ = self.cmd(["savepoint", "remove", "20261118T0800"], self.runner(connected=(LUKS,)), answer="yes\n")
        self.assertIn("disk-a is connected: run `sudo atom-restore send`", result.out)

    def test_a_size_that_cannot_be_read_does_not_stop_the_removal(self):
        self.savepoint("20261118T0800")
        result, _ = self.cmd(["savepoint", "remove", "20261118T0800"], self.runner(du=(1, "", "ERROR")), answer="yes\n")
        self.assertEqual(result.code, 0)
        self.assertIn("frees an unknown amount", result.out)

    def test_dry_run_shows_and_changes_nothing(self):
        self.savepoint("20261118T0800")
        result, runner = self.cmd(["savepoint", "remove", "--dry-run", "20261118T0800"], self.runner(dry=True))
        self.assertEqual(result.code, 0)
        self.assertFalse(runner.mutating_calls())
        self.assertTrue(os.path.isdir(self.path(SNAPS + "/home-savepoint.20261118T0800")))


if __name__ == "__main__":
    unittest.main()
