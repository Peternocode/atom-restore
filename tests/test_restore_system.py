"""restore_system.py: the configuration from the disk, the pool (Q22), the choice of the backup (A1), phase B for
`home`, `--device` (spec 7.2, 7.4, E.21), on the recordings of the fresh base VM image (fresh_system.Fresh). The phases
of the other modules through the command are in their own files: test_restore_os, _etc, _var, _after."""
import argparse
import os
from unittest import mock

import helpers
from fresh_system import POOL_LINE, Fresh, RestoreWorld
from fresh_system import RESTORE_DEVICE as DEVICE
from fresh_system import RESTORE_DISK as DISK
from fresh_system import RESTORE_HOME as HOME
from fresh_system import RESTORE_STAMP as STAMP
from fresh_system import TESTER_GID as GID
from fresh_system import TESTER_UID as UID

from smartsnap import context, errors, progress, restore_system

POOL = helpers.POOL


class DiskAndPoolTests(RestoreWorld):
    def test_without_the_configuration_on_the_disk_nothing_happens(self):
        runner = Fresh(self)
        os.remove(self.path(DISK + "/atom-restore/config.json"))
        out, _ = self.restore(runner)
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("not a backup disk written by `atom-restore send`", str(out.code))
        self.assertEqual(runner.mutating_calls(), [])

    def test_the_pool_is_mounted_and_its_fstab_line_added_keeping_the_old_file(self):
        runner = Fresh(self)
        out, asked = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertIn(["mkdir", "-p", POOL], runner.mutating_calls())
        self.assertIn(["mount", "-o", "subvolid=5", DEVICE, POOL], runner.mutating_calls())
        self.assertEqual(self.read("/etc/fstab"), helpers.fixture("fresh-fstab") + POOL_LINE + "\n")
        self.assertEqual(self.read("/etc/fstab.before-restore.20261115T100000+0000"), helpers.fixture("fresh-fstab"))
        self.assertIn(POOL_LINE, out.out)

    def test_declining_the_pool_changes_nothing(self):
        runner = Fresh(self)
        out, _ = self.restore(runner, answers=(False,))
        self.assertIsInstance(out.code, errors.Declined)
        self.assertEqual(runner.mutating_calls(), [])
        self.assertEqual(self.read("/etc/fstab"), helpers.fixture("fresh-fstab"))

    def test_a_pool_line_for_another_file_system_stops_the_run(self):
        self.put("/etc/fstab", helpers.fixture("fresh-fstab") + "UUID=other /var/mnt/btr_pool btrfs subvolid=5 0 0\n")
        runner = Fresh(self)
        out, _ = self.restore(runner)
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("UUID=other", str(out.code))
        self.assertEqual(runner.mutating_calls(), [])

    def test_a_dry_run_shows_the_pool_and_changes_nothing(self):
        runner = Fresh(self, dry_run=True)
        out, asked = self.restore(runner)
        self.assertEqual(out.code, 0)
        self.assertIn(POOL_LINE, out.out)
        self.assertEqual((asked, runner.mutating_calls()), ([], []))
        self.assertEqual(self.read("/etc/fstab"), helpers.fixture("fresh-fstab"))

    def test_a_system_that_is_not_a_flagship_is_restored_onto_with_a_warning(self):
        """ADR-0037, ADR-0038: the booted image is the one that is warned about; the plan still follows."""
        aurora = "ostree-image-signed:docker://ghcr.io/ublue-os/aurora:stable"
        self.backup(reference=aurora)
        runner = Fresh(self, dry_run=True)
        runner.booted_reference = aurora
        out, _ = self.restore(runner)
        self.assertEqual(out.code, 0)
        self.assertIn("warning: this system runs the image ghcr.io/ublue-os/aurora, which atom-restore is not tested on",
                      out.err)  # a warning is on stderr (text.warn)
        self.assertIn(POOL_LINE, out.out)

    def test_a_flagship_gets_no_warning(self):
        out, _ = self.restore(Fresh(self, dry_run=True))
        self.assertNotIn("not tested on", out.out)

    def test_a_damaged_bundle_stops_before_anything_else(self):
        self.put("/etc/fstab", helpers.fixture("fresh-fstab") + POOL_LINE + "\n")
        self.put(HOME + "/.atom-restore/capture/kargs.txt", "changed\n")
        runner = Fresh(self, pool_mounted=True)
        out, _ = self.restore(runner)
        self.assertIsInstance(out.code, errors.VerificationError)
        self.assertEqual(runner.mutating_calls(), [])
        self.assertFalse(self.exists(POOL + "/.atom-restore-restore"))


class ChoiceTests(RestoreWorld):
    def setUp(self):
        super().setUp()
        self.put("/etc/fstab", helpers.fixture("fresh-fstab") + POOL_LINE + "\n")

    def test_a_home_without_its_var_partner_is_not_chosen(self):
        self.backup(home=DISK + "/bazzite_home/home.20261121T0900")  # newer, but no var.20261121T0900
        out, _ = self.restore(Fresh(self, pool_mounted=True))
        self.assertEqual(self.state()["backup"]["home"], "home." + STAMP)
        self.assertIn("home.%s" % STAMP, out.out)

    def test_a_savepoint_pair_is_chosen_by_date(self):
        self.backup(home=DISK + "/bazzite_home/home-savepoint.20261118T0800")
        self.mkdir(DISK + "/bazzite_var/var-savepoint.20261118T0800")
        self.restore(Fresh(self, pool_mounted=True), date="2026-11-18")
        self.assertEqual(self.state()["backup"]["home"], "home-savepoint.20261118T0800")
        self.assertEqual(self.state()["backup"]["var"], "var-savepoint.20261118T0800")
        self.assertEqual(self.state()["backup"]["kind"], "savepoint")

    def test_a_rerun_continues_the_recorded_backup_and_refuses_another_date(self):
        self.backup(home=DISK + "/bazzite_home/home-savepoint.20261118T0800")
        self.mkdir(DISK + "/bazzite_var/var-savepoint.20261118T0800")
        self.restore(Fresh(self, pool_mounted=True), date="2026-11-18")
        out, _ = self.restore(Fresh(self, pool_mounted=True))  # no --date: the recorded one, not the newest
        self.assertEqual(out.code, 0, out)
        self.assertIn("home-savepoint.20261118T0800", out.out)
        out, _ = self.restore(Fresh(self, pool_mounted=True), date="2026-11-20")
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("a restore of 2026-11-18 08:00 is in progress", str(out.code))


class PhaseBTests(RestoreWorld):
    RECEIVED = POOL + "/_btrbk_snap/home." + STAMP
    ASIDE = POOL + "/home.before-restore.20261115T100000+0000"

    def setUp(self):
        super().setUp()
        self.put("/etc/fstab", helpers.fixture("fresh-fstab") + POOL_LINE + "\n")

    def test_home_is_received_copied_completed_and_exchanged_keeping_the_old_one(self):
        runner = Fresh(self, pool_mounted=True)
        out, _ = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        calls = runner.mutating_calls()
        self.assertIn(["btrfs", "send", HOME, "|", "btrfs", "receive", POOL + "/_btrbk_snap"], calls)
        self.assertIn(["btrfs", "subvolume", "snapshot", self.RECEIVED, POOL + "/home.restored"], calls)
        self.assertIn(["mv", "-T", "--exchange", POOL + "/home.restored", POOL + "/home"], calls)
        self.assertIn(["mv", "-T", POOL + "/home.restored", self.ASIDE], calls)
        # the backup is now `home`, the fresh system's home is kept beside it (D7)
        self.assertEqual(self.read(POOL + "/home/tester/Documents/note.txt"), "from the backup\n")
        self.assertEqual(self.read(self.ASIDE + "/tester/old-file"), "the fresh system's\n")
        self.assertFalse(self.exists(POOL + "/home.restored"))
        self.assertEqual(runner.subvols[POOL + "/home"]["parent"], runner.subvols[self.RECEIVED]["uuid"])
        self.assertTrue(runner.subvols[self.RECEIVED]["ro"])  # stays for the next incremental send (3.4)
        # B4: both excluded subvolumes of home, empty but for the note; the one of var is not touched here
        for sub in ("tester/.cache", "tester/VMs"):
            self.assertIn(POOL + "/home/" + sub, runner.subvols)
            self.assertEqual(os.listdir(self.path(POOL + "/home/" + sub)), ["NOT-BACKED-UP.txt"])
        note = self.read(POOL + "/home/tester/.cache/NOT-BACKED-UP.txt")
        self.assertIn("excluded from the backups", note)
        self.assertIn("recreated it empty on 2026-11-15", note)
        self.assertIn(["chattr", "+C", POOL + "/home.restored/tester/VMs"], calls)
        self.assertNotIn(["chattr", "+C", POOL + "/home.restored/tester/.cache"], calls)
        self.assertIn(["chmod", "700", POOL + "/home.restored/tester/.cache"], calls)
        # labelled for where they will be, not by the pool path (a new subvolume is unlabeled_t)
        self.assertIn(["chcon", "-R", "system_u:object_r:cache_home_t:s0", POOL + "/home.restored/tester/.cache"], calls)
        self.assertIn(["chcon", "-R", "system_u:object_r:user_home_t:s0", POOL + "/home.restored/tester/VMs"], calls)
        self.assertFalse(any("lib/machines" in " ".join(c) for c in calls))
        steps = self.state()["steps"]
        self.assertEqual(sorted(k for k in steps if k.startswith("B")),
                         ["B1", "B2", "B4", "B5", "B6", "B6.accounts", "B6.selinux", "B7", "B7.copy", "B7.receive", "B8"])
        self.assertEqual(self.state()["exchange_home"]["aside"], self.ASIDE)

    def test_a_user_with_another_uid_stops_before_anything_is_received(self):
        """B3, checked before B1 receives anything."""
        self.put("/etc/passwd", "tester:x:%d:%d::/home/tester:/bin/bash\n" % (UID + 1, GID))
        runner = Fresh(self, pool_mounted=True)
        out, _ = self.restore(runner)
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("usermod -u", str(out.code))
        self.assertEqual([c for c in runner.mutating_calls() if c[0] in ("btrfs", "mv")], [])

    def test_a_missing_user_stops_the_run(self):
        self.put("/etc/passwd", "root:x:0:0:root:/root:/bin/bash\n")
        out, _ = self.restore(Fresh(self, pool_mounted=True))
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("create the user with that name first", str(out.code))

    def test_a_crash_after_the_exchange_is_resumed_without_exchanging_back(self):
        crash = Fresh(self, pool_mounted=True, fail=["mv", "-T", POOL + "/home.restored", self.ASIDE])
        out, _ = self.restore(crash)
        self.assertIsInstance(out.code, errors.Failure)
        self.assertNotIn("B5", self.state()["steps"])
        resumed = Fresh(self, pool_mounted=True)
        resumed.subvols = crash.subvols  # the same disk
        out, _ = self.restore(resumed)
        self.assertEqual(out.code, 0, out)
        self.assertNotIn(["mv", "-T", "--exchange", POOL + "/home.restored", POOL + "/home"], resumed.mutating_calls())
        self.assertEqual(self.read(POOL + "/home/tester/Documents/note.txt"), "from the backup\n")
        self.assertEqual(self.read(self.ASIDE + "/tester/old-file"), "the fresh system's\n")

    def test_a_read_of_home_that_fails_stops_before_the_exchange_and_records_nothing(self):
        """ADR-0123: a failed `btrfs subvolume show` of a path that is there is not an absence (it was `old: null`)."""
        failing = Fresh(self, pool_mounted=True, fail=["btrfs", "subvolume", "show", POOL + "/home"])
        out, _ = self.restore(failing)
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("cannot read the subvolume id of %s/home" % POOL, str(out.code))
        self.assertNotIn("exchange_home", self.state())
        self.assertNotIn("B5", self.state()["steps"])
        self.assertNotIn(["mv", "-T", "--exchange", POOL + "/home.restored", POOL + "/home"], failing.mutating_calls())
        again = Fresh(self, pool_mounted=True)
        again.subvols = failing.subvols
        out, _ = self.restore(again)
        self.assertEqual(out.code, 0, out)
        self.assertEqual(self.state()["exchange_home"]["old"], 257)
        self.assertEqual(self.read(self.ASIDE + "/tester/old-file"), "the fresh system's\n")

    def test_without_exchange_two_renames_give_the_same_result(self):
        runner = Fresh(self, pool_mounted=True, exchange=False)
        out, _ = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertIn(["mv", "-T", POOL + "/home", self.ASIDE], runner.mutating_calls())
        self.assertEqual(self.read(POOL + "/home/tester/Documents/note.txt"), "from the backup\n")
        self.assertEqual(self.read(self.ASIDE + "/tester/old-file"), "the fresh system's\n")

    def test_an_interrupted_receive_is_moved_aside_not_deleted(self):
        runner = Fresh(self, pool_mounted=True)
        self.put(self.RECEIVED + "/half", "partial\n")
        runner.subvols[self.RECEIVED] = {"id": 290, "uuid": "u", "parent": "-", "received": "-", "ro": False}
        out, _ = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertEqual(self.read(self.RECEIVED + ".interrupted.20261115T100000+0000/half"), "partial\n")
        self.assertEqual(self.state()["steps"]["B1"]["interrupted_moved_to"], self.RECEIVED + ".interrupted.20261115T100000+0000")

    def test_the_own_unfinished_receive_of_an_earlier_run_is_deleted_and_named(self):
        # ADR-0129 item 5: begun by this restore (recorded before the stream), no Received UUID: it is deleted
        first = Fresh(self, pool_mounted=True, fail=["btrfs", "send"])
        out, _ = self.restore(first)
        self.assertNotEqual(out.code, 0)
        self.assertEqual(self.state()["receiving"], [self.RECEIVED])
        self.put(self.RECEIVED + "/half", "partial\n")
        again = Fresh(self, pool_mounted=True)
        again.subvols[self.RECEIVED] = {"id": 290, "uuid": "u", "parent": "-", "received": "-", "ro": False}
        out, _ = self.restore(again)
        self.assertEqual(out.code, 0, out)
        self.assertIn(["btrfs", "subvolume", "delete", self.RECEIVED], again.mutating_calls())
        self.assertNotIn(["mv", "-T", self.RECEIVED, self.RECEIVED + ".interrupted.20261115T100000+0000"], again.mutating_calls())
        self.assertIsNone(self.state()["steps"]["B1"]["interrupted_moved_to"])
        self.assertIn("Deleted the unfinished receive of an earlier run: %s" % self.RECEIVED, out.out)
        self.assertIn("the unfinished receive of an earlier run (", out.out)  # named in the plan before the yes

    def test_an_unfinished_receive_that_cannot_be_deleted_is_moved_aside_and_the_command_said(self):
        first = Fresh(self, pool_mounted=True, fail=["btrfs", "send"])
        self.restore(first)
        again = Fresh(self, pool_mounted=True, fail=["btrfs", "subvolume", "delete"])
        again.subvols[self.RECEIVED] = {"id": 290, "uuid": "u", "parent": "-", "received": "-", "ro": False}
        self.put(self.RECEIVED + "/half", "partial\n")
        out, _ = self.restore(again)
        self.assertEqual(out.code, 0, out)
        aside = self.RECEIVED + ".interrupted.20261115T100000+0000"
        self.assertEqual(self.read(aside + "/half"), "partial\n")
        self.assertIn("sudo btrfs subvolume delete %s" % aside, out.err)

    def test_the_sum_of_home_and_var_that_does_not_fit_the_pool_is_refused_at_the_start(self):
        """ADR-0132: one sum before the copy of A0, so a restore that cannot finish changes nothing."""
        runner = Fresh(self, pool_mounted=True)
        with mock.patch("smartsnap.context.fs_usage", return_value={"free_bytes": context.RESERVE + 10, "used_bytes": 0}):
            out, asked = self.restore(runner)
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("home and var of the backup together needs", str(out.code))
        self.assertIn("nothing was changed", str(out.code))
        self.assertFalse(runner.mutating_calls())
        self.assertNotIn("Apply?", asked)

    def test_a_sum_that_fits_is_said_and_recorded_once(self):
        runner = Fresh(self, pool_mounted=True)
        out, _ = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertRegex(out.out, r"Space on the pool: home .* \+ var .* = .* at most; free ")
        self.assertEqual(set(self.state()["space"]), {"home", "var"})
        self.assertEqual(out.out.count("Space on the pool"), 1)
        measured = [c[-1] for c, _ in runner.calls if c[:2] == ["du", "-sb"]]
        self.assertEqual(len(measured), 2, measured)  # the backup's home and var, once each

    def test_a_home_that_does_not_fit_the_pool_is_refused_before_the_yes_and_nothing_is_changed(self):
        runner = Fresh(self, pool_mounted=True)
        with mock.patch.object(restore_system, "check_space"), \
                mock.patch("smartsnap.context.fs_usage", return_value={"free_bytes": context.RESERVE + 10, "used_bytes": 0}):
            out, asked = self.restore(runner)
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("the home of the backup needs", str(out.code))
        self.assertIn("nothing was changed", str(out.code))
        self.assertFalse([c for c in runner.mutating_calls() if "receive" in c])

    def test_the_receive_of_home_knows_its_size_from_the_sum_of_the_start(self):
        """Q46, ADR-0135: the line of B1 says "about" a share and a time left, from the size measured at the start."""
        seen = []
        real = restore_system.transfer.watch

        def spy(what, total=None, **kw):
            seen.append((what, total))
            return real(what, total, **kw)
        with mock.patch.object(restore_system.transfer, "watch", spy):
            out, _ = self.restore(Fresh(self, pool_mounted=True))
        self.assertEqual(out.code, 0, out)
        sizes = self.state()["space"]
        self.assertIn(("B1 receiving home", sizes["home"]), seen)

    def test_the_steam_manifests_of_an_excluded_common_are_found_and_nothing_else(self):
        """ADR-0136 (Q47): only `appmanifest_*.acf` beside an excluded `steamapps/common`."""
        lib = "tester/.local/share/Steam/steamapps"
        for name in ("appmanifest_10.acf", "appmanifest_20.acf", "libraryfolders.vdf"):
            self.put(POOL + "/home.restored/%s/%s" % (lib, name), "x")
        self.put(POOL + "/home.restored/tester/other/appmanifest_30.acf", "x")
        ctx = self.make_ctx(Fresh(self, pool_mounted=True))
        entries = [{"path": lib + "/common"}, {"path": "tester/.cache"}]
        base = POOL + "/home.restored/" + lib
        self.assertEqual(restore_system.steam_manifests(ctx, POOL + "/home.restored", entries),
                         [base + "/appmanifest_10.acf", base + "/appmanifest_20.acf"])
        self.assertEqual(restore_system.steam_manifests(ctx, POOL + "/home.restored", entries[1:]), [])

    def test_the_steam_manifests_of_games_that_are_not_in_the_backup_are_dropped_at_b4(self):
        """ADR-0136 (Q47): the library is listed as installed by its manifests, so they go with the files that are not
        backed up; the other files of `steamapps` stay."""
        lib = "tester/.local/share/Steam/steamapps"
        steam = {"subvolume": "home", "path": lib + "/common", "id": 280, "nocow": False, "uid": 1000, "gid": 1000,
                 "mode": 0o755}
        self.backup(subvolumes=[steam])
        for name in ("appmanifest_10.acf", "libraryfolders.vdf"):
            self.put(HOME + "/%s/%s" % (lib, name), "x")
        runner = Fresh(self, pool_mounted=True)
        out, _ = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertIn("drop the Steam manifests (appmanifest_*.acf)", out.out)
        self.assertFalse(self.exists(POOL + "/home/%s/appmanifest_10.acf" % lib))
        self.assertTrue(self.exists(POOL + "/home/%s/libraryfolders.vdf" % lib))
        self.assertTrue(self.exists(POOL + "/home/%s/common/NOT-BACKED-UP.txt" % lib))
        self.assertTrue(self.exists(HOME + "/%s/appmanifest_10.acf" % lib))  # the backup itself is not changed

    def test_a_received_snapshot_from_an_earlier_run_is_not_received_again(self):
        first = Fresh(self, pool_mounted=True, fail=["btrfs", "subvolume", "snapshot"])
        self.restore(first)
        again = Fresh(self, pool_mounted=True)
        again.subvols = first.subvols
        out, _ = self.restore(again)
        self.assertEqual(out.code, 0, out)
        receives = [c[-1] for c in again.mutating_calls() if "receive" in c]
        self.assertEqual(receives, [POOL + "/_btrbk_snap"])  # var's (B7), not home's again
        self.assertIn("var.", [c for c in again.mutating_calls() if "receive" in c][0][2])

    def test_a_receive_without_a_received_uuid_stops_at_b1(self):
        """The check of B1: what arrived must be a received subvolume, or no incremental send can follow (3.4)."""
        runner = Fresh(self, pool_mounted=True)
        runner.receive_without_uuid = True
        out, _ = self.restore(runner)
        self.assertIsInstance(out.code, errors.VerificationError)
        self.assertNotIn("B1", self.state()["steps"])
        self.assertFalse([c for c in runner.mutating_calls() if c[:3] == ["btrfs", "subvolume", "snapshot"]])

    def test_a_read_only_copy_of_home_stops_at_b2(self):
        """The check of B2: `home.restored` is a writable snapshot of what B1 received."""
        runner = Fresh(self, pool_mounted=True)
        runner.readonly_snapshots.add(POOL + "/home.restored")
        out, _ = self.restore(runner)
        self.assertIsInstance(out.code, errors.VerificationError)
        self.assertIn("B1", self.state()["steps"])
        self.assertNotIn("B2", self.state()["steps"])

    def test_an_fstab_line_that_would_fail_at_boot_is_reported(self):
        self.put("/etc/fstab", helpers.fixture("fresh-fstab") + POOL_LINE + "\n"
                 "UUID=bc31db78-3db7-4263-a087-d4cf7aaa90d4 /data btrfs subvol=data 0 0\n")
        out, _ = self.restore(Fresh(self, pool_mounted=True))
        self.assertIsInstance(out.code, errors.VerificationError)
        self.assertIn("/data: subvolume data does not exist", str(out.code))

    def test_an_excluded_path_with_content_in_the_backup_stops_the_step(self):
        self.put(HOME + "/tester/.cache/unexpected", "x")
        out, _ = self.restore(Fresh(self, pool_mounted=True))
        self.assertIsInstance(out.code, errors.VerificationError)
        self.assertIn("recorded as an excluded subvolume", str(out.code))
        self.assertNotIn("B5", self.state()["steps"])


class IdentityTests(RestoreWorld):
    """The identity of the computer (7.4, ADR-0061): one item of the template before B6, its default from
    `same_machine`, stored once confirmed; `--identity` answers it."""
    MACHINE = {"sys_vendor": "LENOVO", "board_name": "LNVNB161216", "product_name": "82B5", "product_uuid": None,
               "bluetooth_adapters": []}

    def setUp(self):
        super().setUp()
        self.put("/etc/fstab", helpers.fixture("fresh-fstab") + POOL_LINE + "\n")
        self.backup(machine=self.MACHINE, etc_diff="M    hostname\n", etc_files={"hostname": "old-name\n"})
        self.put("/etc/hostname", "fresh-name\n")

    def this_machine(self):
        for field in ("sys_vendor", "board_name", "product_name"):
            self.put("/sys/class/dmi/id/" + field, self.MACHINE[field] + "\n")

    def test_on_another_computer_the_default_is_new_and_hostname_stays(self):
        self.put("/sys/class/dmi/id/sys_vendor", "OtherMaker\n")
        out, asked = self.restore(Fresh(self, pool_mounted=True), answers=("c", True), identity=None)  # a copy; Apply
        self.assertEqual(out.code, 0, out)
        self.assertEqual(asked[:2], ["restore or copy?", "Apply?"])  # the scenario first (ADR-0132)
        self.assertIn("restore: the computer of the backup is this one, or it is gone for good (it moved here)", out.out)
        self.assertIn("copy:    the computer of the backup stays in use; this one gets an identity of its own", out.out)
        self.assertIn("the machine looks like another one: sys_vendor: OtherMaker here, LENOVO in the backup", out.out)
        self.assertEqual(self.read("/etc/hostname"), "fresh-name\n")
        self.assertEqual(self.state()["identity"], {"answer": "new", "default": "new"})

    def test_on_the_same_computer_the_default_keeps_the_identity(self):
        self.this_machine()
        out, _ = self.restore(Fresh(self, pool_mounted=True), answers=("r", True, ""), identity=None)  # restore, Apply, /etc
        self.assertEqual(out.code, 0, out)
        self.assertIn("the machine looks like the same one: sys_vendor: the same; board_name: the same; product_name: the same",
                      out.out)
        self.assertEqual(self.read("/etc/hostname"), "old-name\n")

    def test_the_answer_of_the_person_is_kept_whatever_the_default(self):
        self.this_machine()
        out, _ = self.restore(Fresh(self, pool_mounted=True), answers=("c", True, ""), identity=None)  # the default is restore
        self.assertEqual(out.code, 0, out)
        self.assertEqual(self.read("/etc/hostname"), "fresh-name\n")
        self.assertEqual(self.state()["identity"], {"answer": "new", "default": "backup"})

    def test_the_flag_answers_it_over_an_earlier_answer_until_b6(self):
        self.this_machine()
        out, _ = self.restore(Fresh(self, pool_mounted=True), answers=("r", False), identity=None)  # scenario kept, gate no
        self.assertIsInstance(out.code, errors.Declined)
        self.assertEqual(self.state()["identity"]["answer"], "backup")
        out, _ = self.restore(Fresh(self, pool_mounted=True), identity="new")
        self.assertEqual(out.code, 0, out)
        self.assertEqual(self.read("/etc/hostname"), "fresh-name\n")
        self.assertEqual(self.state()["identity"], {"answer": "new", "default": "backup"})
        self.put("/proc/sys/kernel/random/boot_id", "boot-2\n")  # the reboot B9 asked for
        out, _ = self.restore(Fresh(self, pool_mounted=True), identity="backup")
        self.assertIn("/etc was transferred already (B6) with the identity new; --identity is not applied again",
                      out.out)


class RunLogTests(RestoreWorld):
    """ADR-0116: the text of `restore system` is kept in the pool, and a run after a reboot says what it continues."""

    MACHINE = IdentityTests.MACHINE
    this_machine = IdentityTests.this_machine

    def setUp(self):  # a backup whose /etc differs from the fresh system's
        super().setUp()
        self.put("/etc/fstab", helpers.fixture("fresh-fstab") + POOL_LINE + "\n")
        self.backup(machine=self.MACHINE, etc_diff="M    hostname\n", etc_files={"hostname": "old-name\n"})
        self.put("/etc/hostname", "fresh-name\n")

    def log(self):
        return self.read(POOL + "/.atom-restore-restore/run.log")

    def test_the_text_of_the_run_is_kept_under_a_header_with_the_command(self):
        self.this_machine()
        out, _ = self.restore(Fresh(self, pool_mounted=True), answers=("r", True, ""), identity=None)
        self.assertEqual(out.code, 0, out)
        text = self.log()
        self.assertRegex(text, r"^\n=== \S+  atom-restore restore system --backup-root ")
        self.assertIn("Backup: ", text)
        self.assertIn("What is this restore?", text)

    def test_a_run_after_the_reboot_of_phase_b_says_which_phase_it_continues_and_adds_to_the_log(self):
        self.this_machine()
        self.restore(Fresh(self, pool_mounted=True), identity="new")
        before = self.log()
        self.put("/proc/sys/kernel/random/boot_id", "boot-2\n")  # the reboot B9 asked for
        out, _ = self.restore(Fresh(self, pool_mounted=True), identity="new")
        self.assertIn("Continuing after the reboot of phase B: phase C is left", out.out)
        self.assertTrue(self.log().startswith(before))
        self.assertEqual(self.log().count("=== "), 2)


class WhereTheDiskIsTests(RestoreWorld):
    """Section 8: exactly one of --backup-root and --device; --passphrase-file only with --device (E.21)."""

    def call(self, **where):
        args = argparse.Namespace(**dict(dict(backup_root=None, device=None, passphrase_file=None, date=None), **where))
        return helpers.call(restore_system.cmd_restore_system, self.make_ctx(Fresh(self)), args, line=lambda q: None)

    def test_both_or_neither_is_refused(self):
        for where in ({}, {"backup_root": DISK, "device": "/dev/vdz2"}):
            out = self.call(**where)
            self.assertIsInstance(out.code, errors.UsageError, where)
            self.assertIn("exactly one of --backup-root", str(out.code))

    def test_a_passphrase_file_needs_the_device(self):
        out = self.call(backup_root=DISK, passphrase_file="/root/pass")
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("--passphrase-file goes with --device", str(out.code))


class HintOfTheDiskThatCannotBeOpenedTests(RestoreWorld):
    """ADR-0119 item 2: when the continuation cannot open the backup disk and a restore is recorded, the last line says
    how to stop it; with nothing recorded it says nothing of the kind."""

    def call(self):
        args = argparse.Namespace(backup_root=None, device=DEVICE, passphrase_file=None, date=None)
        failing = mock.patch.object(restore_system.restore_disk, "opened", side_effect=errors.PreconditionError("no such disk"))
        with failing:
            return helpers.call(restore_system.cmd_restore_system, self.make_ctx(Fresh(self, pool_mounted=True)), args,
                                line=lambda q: None)

    def test_a_recorded_restore_gets_the_hint(self):
        self.put(POOL + "/.atom-restore-restore/state.json", "{}")
        out = self.call()
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertEqual(str(out.code).splitlines(), ["no such disk", progress.ABANDON_HINT])

    def test_without_a_record_the_error_is_as_it_was(self):
        out = self.call()
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertEqual(str(out.code), "no such disk")


class HoldTerminalTests(helpers.TestCase):
    """Step 8 of 10.4: the terminal of the continuation is held after a refusal until Enter (ADR-0130)."""

    def hold(self, code, **flags):
        asked = []
        args = argparse.Namespace(**dict(dict(hold_terminal=True, abandon=False), **flags))
        out = helpers.call(restore_system.hold_terminal, args, code, line=lambda q: asked.append(q))
        return asked, out.err

    def test_a_refusal_in_the_entry_that_asked_for_it_waits_for_enter_and_says_what_it_means(self):
        asked, err = self.hold(3)
        self.assertEqual(asked, ["Press Enter to close this window."])
        self.assertIn("it goes on from this step when the same command is run again", err)
        self.assertIn("restore system --abandon", err)

    def test_nothing_is_held_for_a_success_an_abandon_or_a_run_the_entry_did_not_make(self):
        self.assertEqual(self.hold(0)[0], [])
        self.assertEqual(self.hold(3, abandon=True)[0], [])
        self.assertEqual(self.hold(3, hold_terminal=False)[0], [])
