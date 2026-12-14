import json
import os
import unittest

import helpers
from helpers import FakeRunner, capture_rules, fixture, put_recorded_machine
from smartsnap import cli, config, differences, errors, send, target

LUKS = "0e1c2d3f-4a5b-6c7d-8e9f-a0b1c2d3e4f5"
BTRFS = "1f2e3d4c-5b6a-7988-97a6-b5c4d3e2f101"
OTHER_LUKS = "aaaaaaaa-4a5b-6c7d-8e9f-a0b1c2d3e4f5"
OTHER_BTRFS = "bbbbbbbb-5b6a-7988-97a6-b5c4d3e2f101"
DEVICE = "/dev/sdb2"
MOUNT = "/run/atom-restore/target"
CONF = "/etc/atom-restore/btrbk.conf"
KEY = "/etc/atom-restore/keys/%s.key" % LUKS
DISK_A = config.Target(LUKS, BTRFS, "disk-a")
DISK_B = config.Target(OTHER_LUKS, OTHER_BTRFS, "disk-b")


def marker(luks=LUKS, btrfs=BTRFS, **over):
    m = {"format": 1, "tool": "atom-restore", "target_id": luks, "luks_uuid": luks, "btrfs_uuid": btrfs, "name": "x"}
    m.update(over)
    return json.dumps(m)


def lsblk_luks(*pairs):
    return json.dumps({"blockdevices": [{"name": dev.rsplit("/", 1)[1], "path": dev, "uuid": uuid.upper(), "fstype": "crypto_LUKS"}
                                        for dev, uuid in pairs]})


def lsblk_tree(device, *mappings):
    """`lsblk -J -b -o ...` of the disk's device, with the mappings open on it: (name, mount points)."""
    children = [{"name": n, "path": "/dev/mapper/" + n, "type": "crypt", "mountpoints": list(m) or [None]}
                for n, m in mappings]
    return json.dumps({"blockdevices": [dict({"name": device.rsplit("/", 1)[1], "path": device, "type": "part",
                                              "fstype": "crypto_LUKS", "mountpoints": [None]},
                                             **({"children": children} if children else {}))]})


def rules(**over):
    r = {
        "lsblk": (0, lsblk_luks((DEVICE, LUKS)), ""),
        "holders": (0, lsblk_tree(DEVICE), ""),
        "fs": (0, BTRFS + "\n", ""),
        "mounted": (1, "", ""),
        "mount": (0, "", ""),
        "umount": (0, "", ""),
        "open": (0, "", ""),
        "close": (0, "", ""),
        "clean": (0, "", ""),
        "run": (0, fixture("btrbk-summary.txt"), ""),
        "resume": (0, "", ""),
        "delete": (0, "", ""),
        "notify": (0, "", ""),
    }
    r.update(over)
    return capture_rules() + [
        (["systemctl", "is-enabled"], 0, "enabled\n", ""),
        (["systemctl", "is-active"], 0, "active\n", ""),
        (["logger"], 0, "", ""),
        (["journalctl"], 0, "", ""),
        (["lsblk", "-J", "-o", "NAME,PATH,UUID,FSTYPE"], *r["lsblk"]),
        (["lsblk", "-J", "-b", "-o"], *r["holders"]),
        (["findmnt", "-n", "-o", "UUID", "-M"], *r["fs"]),
        (["findmnt", "-n", "-M"], *r["mounted"]),
        (["cryptsetup", "open"], *r["open"]),
        (["cryptsetup", "close"], *r["close"]),
        (["mount"], *r["mount"]),
        (["umount", "-l"], 0, "", ""),
        (["umount"], *r["umount"]),
        (["btrbk", "-c", CONF, "clean"], *r["clean"]),
        (["btrbk", "-c", CONF, "run", "mirror"], *r["run"]),
        (["btrbk", "-c", CONF, "resume", "savepoint"], *r["resume"]),
        (["btrfs", "subvolume", "delete"], *r["delete"]),
        (["runuser"], *r["notify"]),
    ]


class SendWorld(helpers.Machine):
    def setUp(self):
        super().setUp()
        put_recorded_machine(self)  # `send` runs `capture` before the mirror snapshot
        self.put(CONF, "# generated\n")
        self.put("/etc/atom-restore/config.json", helpers.config_json(user="pedro"))
        self.put(KEY, "key", 0o400)
        self.put("/usr/local/bin/atom-restore", "TOOL", 0o755)
        self.put("/usr/local/bin/btrbk", "BTRBK", 0o755)
        self.put("/run/user/1000/bus")  # a desktop session for the notification
        self.disk(marker())

    def disk(self, marker_text, directories=("atom-restore", "bazzite_home", "bazzite_var")):
        """What the mounted disk shows at the mount point (the fake runner mounts nothing)."""
        import shutil
        shutil.rmtree(self.path(MOUNT), ignore_errors=True)
        for d in directories:
            self.mkdir(MOUNT + "/" + d)
        if marker_text is not None:
            self.put(MOUNT + "/.atom-restore-target", marker_text)

    def cfg(self, *targets):
        return config.Config(user="pedro", targets=list(targets or [DISK_A]))

    def send(self, runner=None, cfg=None, *argv):
        runner = runner or FakeRunner(rules())
        args = cli.build_parser().parse_args(["send"] + list(argv))
        result = helpers.call(send.cmd_send, self.ctx(runner, cfg or self.cfg(), config_path="/etc/atom-restore/config.json"), args)
        return result.code, result.out, result.err, runner

    def state(self):
        with open(self.state_path) as fh:
            return json.load(fh)["targets"]


class HappyPathTests(SendWorld):
    def test_the_commands_in_the_order_of_the_spec_and_nothing_else_is_changed(self):
        code, out, _, runner = self.send()
        self.assertEqual(code, 0)
        self.assertEqual(runner.mutating_calls(), [
            ["cryptsetup", "open", "--key-file", KEY, DEVICE, "atom-restore-target"],
            ["mount", "-o", "ro,compress=zstd:3,noatime", "/dev/mapper/atom-restore-target", MOUNT],
            ["mount", "-o", "remount,rw", MOUNT],
            ["btrbk", "-c", CONF, "clean"],
            ["btrbk", "-c", CONF, "run", "mirror"],
            ["btrbk", "-c", CONF, "resume", "savepoint"],
            ["umount", MOUNT],
            ["cryptsetup", "close", "atom-restore-target"],
        ])
        self.assertIn("disk-a: done, safe to unplug", out)
        self.assertIn("sent 3 snapshot(s) (1 full, 2 incremental), 1 removed by the retention", out)

    def test_the_result_is_recorded_for_this_disk_only(self):
        self.send()
        entry = self.state()[LUKS]
        self.assertEqual((entry["name"], entry["last_ok"], entry["last_error"]), ("disk-a", True, None))
        self.assertEqual((entry["snapshots_sent"], entry["snapshots_full"], entry["snapshots_deleted"]), (3, 1, 1))
        self.assertEqual(entry["last_success"], entry["last_attempt"])
        self.assertEqual(sorted(k for k in entry if k.endswith("_bytes")), ["free_bytes", "used_bytes"])  # what `check` reads
        self.assertEqual(list(self.state()), [LUKS])

    def test_the_person_is_told_it_is_safe_to_unplug(self):
        _, _, _, runner = self.send()
        sent = [c for c, _ in runner.calls if c[0] == "runuser" and "notify-send" in c]
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0][-2], "atom-restore: disk-a is backed up")
        self.assertIn("Safe to unplug", sent[0][-1])
        self.assertIn("--urgency=normal", sent[0])

    def test_no_notification_without_a_configured_user(self):
        cfg = config.Config(targets=[DISK_A])
        _, _, _, runner = self.send(cfg=cfg)
        self.assertFalse([c for c, _ in runner.calls if c[0] == "runuser" and "notify-send" in c])

    def test_the_bundle_is_captured_after_the_cleanup_and_before_the_mirror_snapshot(self):
        _, _, _, runner = self.send()
        names = [" ".join(c[:4]) if c[0] == "btrbk" else c[0] for c, _ in runner.calls]
        self.assertLess(names.index("btrbk -c %s clean" % CONF), names.index("tar"))
        self.assertLess(names.index("tar"), names.index("btrbk -c %s run" % CONF))
        self.assertTrue(self.exists("/var/home/.atom-restore/capture/manifest.json"))

    def test_the_mirror_snapshot_is_recorded_for_this_machine(self):
        self.send()
        with open(self.state_path) as fh:
            local = json.load(fh)["local"]
        self.assertEqual((local["last_success"], local["bundle"]), ("2026-11-15T10:00:00Z", "written"))
        self.assertIn("pool_free_bytes", local)

    def test_the_disk_is_made_writable_only_after_the_marker_was_checked(self):
        _, _, _, runner = self.send()
        names = [(c[0], c[2] if c[0] == "mount" else "") for c in runner.mutating_calls()]
        self.assertLess(names.index(("mount", "ro,compress=zstd:3,noatime")), names.index(("mount", "remount,rw")))


class RefreshTests(SendWorld):
    def read(self, rel):
        with open(self.path(MOUNT + "/atom-restore/" + rel), "rb") as fh:
            return fh.read()

    def test_the_tool_btrbk_and_the_configuration_are_copied_to_the_disk(self):
        self.send()
        self.assertEqual((self.read("atom-restore"), self.read("btrbk"), self.read("config.json")),
                         (b"TOOL", b"BTRBK", helpers.config_json(user="pedro").encode()))
        self.assertEqual(os.stat(self.path(MOUNT + "/atom-restore/atom-restore")).st_mode & 0o7777, 0o755)

    def test_the_readme_is_written_for_this_disk(self):
        """E.22: every send writes README.txt anew, naming this disk, its LUKS UUID, the user and the booted image
        (the recorded status), which is the system to install (M11, 10.3)."""
        self.put(MOUNT + "/README.txt", "the text of an older version\n")
        self.send()
        with open(self.path(MOUNT + "/README.txt")) as fh:
            text = fh.read()
        found = differences.read_last(self.ctx(FakeRunner([]), self.cfg()))  # the list of the capture this send took (E.23)
        self.assertEqual(text, target.readme_text(self.cfg(), DISK_A.luks_uuid, DISK_A.name,
                                                  image="ghcr.io/ublue-os/bazzite-nvidia-open",
                                                  not_restored=differences.lines(found, reasons=True)))
        self.assertIn("WHAT A RESTORE DOES NOT BRING BACK", text)
        with open(self.path(MOUNT + "/atom-restore/differences.json")) as fh:
            self.assertEqual(json.load(fh), {"rules": found})
        self.assertIn("boot\n   the same image, ghcr.io/ublue-os/bazzite-nvidia-open: the restore refuses another one", text)
        self.assertIn("--device /dev/disk/by-uuid/%s --reboot" % DISK_A.luks_uuid.lower(), text)
        self.assertIn('backup disk "%s"' % DISK_A.name, text)

    def test_the_readme_names_the_newest_home_snapshot_in_its_example(self):
        """E.22: a real directory in the example of copying a file, not `home.<time>`; savepoints and var are not it."""
        for name in ("bazzite_home/home.20261122T0542", "bazzite_home/home.20261123T1843",
                     "bazzite_home/home.20261123T1843_1", "bazzite_home/home-savepoint.20261124T0900",
                     "bazzite_var/var.20261124T1000"):
            self.mkdir(MOUNT + "/" + name)
        self.send()
        with open(self.path(MOUNT + "/README.txt")) as fh:
            text = fh.read()
        self.assertIn("/bazzite_home/home.20261123T1843_1/pedro/Documents/file .", text)
        self.assertIn("(here from home.20261123T1843_1, the newest when this text was written)", text)
        self.assertNotIn("home.<time>/", text)

    def test_the_generated_files_are_copied_too(self):
        self.send()
        names = sorted(os.listdir(self.path(MOUNT + "/atom-restore/generated")))
        self.assertIn("btrbk.conf", names)
        self.assertIn("90-atom-restore.rules", names)
        self.assertIn("atom-restore-send.service", names)

    def test_files_that_did_not_change_are_not_rewritten(self):
        self.send()
        p = self.path(MOUNT + "/atom-restore/atom-restore")
        before = os.stat(p).st_ino
        self.send()
        self.assertEqual(os.stat(p).st_ino, before)
        self.put("/usr/local/bin/atom-restore", "NEW TOOL", 0o755)
        self.send()
        self.assertEqual(self.read("atom-restore"), b"NEW TOOL")

    def test_a_missing_source_is_a_warning_not_a_failure(self):
        os.remove(self.path("/usr/local/bin/btrbk"))
        code, _, err, _ = self.send()
        self.assertEqual(code, 0)
        self.assertIn("warning: /usr/local/bin/btrbk is not there", err)  # a warning is on stderr (text.warn)
        self.assertEqual(self.state()[LUKS]["warnings"], 1)


class ForeignDiskTests(SendWorld):
    """T-foreign: a disk that is not the enrolled one is never written to."""

    def assert_untouched(self, runner, code):
        self.assertIsInstance(code, errors.Failure)
        calls = [c for c in runner.mutating_calls()]
        self.assertNotIn(["mount", "-o", "remount,rw", MOUNT], calls)
        self.assertFalse([c for c in calls if c[0] == "btrbk"])
        self.assertEqual(calls[-2:], [["umount", MOUNT], ["cryptsetup", "close", "atom-restore-target"]])  # and left as found
        self.assertFalse(os.path.exists(self.path(MOUNT + "/atom-restore/atom-restore")))

    def test_a_disk_without_a_marker(self):
        self.disk(None)
        code, _, _, runner = self.send()
        self.assert_untouched(runner, code)
        self.assertIn("is not a atom-restore backup disk", str(code))

    def test_a_marker_that_names_another_disk(self):
        self.disk(marker(luks=OTHER_LUKS))
        code, _, _, runner = self.send()
        self.assert_untouched(runner, code)
        self.assertIn("names another disk", str(code))

    def test_a_marker_copied_onto_another_file_system(self):
        runner = FakeRunner(rules(fs=(0, OTHER_BTRFS + "\n", "")))
        code, _, _, runner = self.send(runner)
        self.assert_untouched(runner, code)
        self.assertIn("not the one enrolled", str(code))

    def test_a_disk_that_lacks_the_directories(self):
        self.disk(marker(), directories=("atom-restore", "bazzite_home"))
        code, _, _, runner = self.send()
        self.assert_untouched(runner, code)
        self.assertIn("lacks bazzite_var", str(code))

    def test_a_disk_that_is_not_enrolled_is_never_opened(self):
        runner = FakeRunner(rules(lsblk=(0, lsblk_luks(("/dev/sdc2", OTHER_LUKS), (DEVICE, LUKS)), "")))
        self.send(runner)
        opened = [c for c in runner.mutating_calls() if c[:2] == ["cryptsetup", "open"]]
        self.assertEqual([c[-2] for c in opened], [DEVICE])

    def test_the_failure_is_recorded_and_the_last_success_survives(self):
        self.send()
        first = self.state()[LUKS]["last_success"]
        self.disk(None)
        self.send()
        entry = self.state()[LUKS]
        self.assertEqual((entry["last_ok"], entry["last_success"]), (False, first))
        self.assertIn("not a atom-restore backup disk", entry["last_error"])


class FailureTests(SendWorld):
    def test_a_disk_opened_by_hand_is_left_alone_and_the_way_out_is_named(self):
        """T-hands-off, case 3: open under another name and mounted; nothing is opened, mounted or written."""
        runner = FakeRunner(rules(holders=(0, lsblk_tree(DEVICE, ("backup-hand", ["/mnt/hand"])), "")))
        code, _, _, runner = self.send(runner)
        self.assertIsInstance(code, errors.Failure)
        self.assertIn("disk-a (%s) is open by hand as /dev/mapper/backup-hand and mounted at /mnt/hand" % DEVICE, str(code))
        self.assertIn("When the work is done: umount /mnt/hand; cryptsetup close backup-hand.", str(code))
        self.assertIn("To keep atom-restore from starting during such work: sudo touch /run/atom-restore.hands-off, "
                      "and when done: sudo rm /run/atom-restore.hands-off", str(code))  # 9.2
        self.assertEqual(runner.mutating_calls(), [])
        self.assertIn("open by hand", self.state()[LUKS]["last_error"])

    def test_a_disk_opened_by_hand_and_not_mounted(self):
        runner = FakeRunner(rules(holders=(0, lsblk_tree(DEVICE, ("backup-hand", [])), "")))
        code, _, _, runner = self.send(runner)
        self.assertIn("is open by hand as /dev/mapper/backup-hand; atom-restore does not touch", str(code))
        self.assertIn("When the work is done: cryptsetup close backup-hand.", str(code))
        self.assertEqual(runner.mutating_calls(), [])

    def test_btrbk_clean_failing_stops_before_the_snapshot_and_cleans_up(self):
        runner = FakeRunner(rules(clean=(1, "", "ERROR: cannot read the target")))
        code, _, _, runner = self.send(runner)
        self.assertIsInstance(code, errors.Failure)
        self.assertIn("btrbk clean failed (exit 1)", str(code))
        self.assertIn("cannot read the target", str(code))
        self.assertFalse([c for c in runner.mutating_calls() if c[0] == "btrbk" and c[3] != "clean"])
        self.assertEqual(runner.mutating_calls()[-2:], [["umount", MOUNT], ["cryptsetup", "close", "atom-restore-target"]])

    def test_a_partial_btrbk_run_is_a_failure(self):
        # btrbk exits with 10 when a task aborted, and prints what it did
        runner = FakeRunner(rules(run=(10, ">>> /t/home.1\n!!! Target \"/t/bazzite_var\" aborted: no space left\n", "")))
        code, _, _, _ = self.send(runner)
        self.assertIsInstance(code, errors.Failure)
        self.assertIn("btrbk run mirror failed (exit 10)", str(code))
        self.assertFalse(self.state()[LUKS]["last_ok"])

    def test_errors_in_the_summary_are_a_failure_even_when_btrbk_exits_0(self):
        runner = FakeRunner(rules(resume=(0, "!!! Aborted: something\n", "")))  # in the savepoint transfer
        code, _, _, _ = self.send(runner)
        self.assertIn("btrbk reported errors", str(code))

    def test_a_missing_key_file_is_said_before_anything_is_opened(self):
        os.remove(self.path(KEY))
        code, _, _, runner = self.send()
        self.assertIsInstance(code, errors.Failure)
        self.assertIn("key file", str(code))
        self.assertFalse(runner.mutating_calls())

    def test_a_cleanup_that_fails_does_not_hide_the_real_error(self):
        runner = FakeRunner(rules(run=(1, "", "the real error"), umount=(32, "", "target is busy"),
                                  close=(5, "", "device is in use")))
        with self.assertLogs("atom-restore", "WARNING") as logs:
            code, _, _, runner = self.send(runner)
        self.assertIn("the real error", str(code))
        self.assertIn(["umount", "-l", MOUNT], runner.mutating_calls())  # a mount that will not go is detached
        self.assertEqual(len(logs.output), 2)  # `umount` and `cryptsetup close` failed; `umount -l` worked
        self.assertTrue([m for m in logs.output if "target is busy" in m])
        self.assertTrue([m for m in logs.output if "device is in use" in m])

    class TwoDisks(FakeRunner):
        """Mounting a disk shows its own content at the mount point, as the real system would."""

        def __init__(self, world, contents, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.world, self.contents, self.current = world, contents, None

        def _spawn(self, argv, *, input, text, timeout):
            if argv[:2] == ["cryptsetup", "open"]:
                self.current = argv[-2]
            if argv[0] == "mount" and "ro,compress=zstd:3,noatime" in argv:
                self.world.disk(self.contents[self.current])
            return super()._spawn(argv, input=input, text=text, timeout=timeout)

    def test_one_disk_failing_does_not_stop_the_other(self):
        self.put("/etc/atom-restore/keys/%s.key" % OTHER_LUKS, "key", 0o400)
        both = lsblk_luks((DEVICE, LUKS), ("/dev/sdc2", OTHER_LUKS))
        # the first disk shows the marker of the second; the second is right
        runner = self.TwoDisks(self, {DEVICE: marker(luks=OTHER_LUKS), "/dev/sdc2": marker(OTHER_LUKS, OTHER_BTRFS)},
                               rules(lsblk=(0, both, ""), fs=(0, OTHER_BTRFS + "\n", "")))
        code, out, _, _ = self.send(runner, self.cfg(DISK_A, DISK_B))
        self.assertIsInstance(code, errors.Failure)
        self.assertIn("1 of 2 backup disk(s) failed", str(code))
        self.assertIn("disk-a", str(code))
        self.assertNotIn("disk-b:", str(code))
        self.assertIn("disk-b: done, safe to unplug", out)
        entries = self.state()
        self.assertEqual((entries[LUKS]["last_ok"], entries[OTHER_LUKS]["last_ok"]), (False, True))


class PreconditionTests(SendWorld):
    def test_no_disk_enrolled(self):
        code, _, _, runner = self.send(cfg=config.Config(user="pedro"))
        self.assertIsInstance(code, errors.PreconditionError)
        self.assertIn("disk enroll", str(code))
        self.assertFalse(runner.calls)

    def test_not_installed(self):
        os.remove(self.path(CONF))
        code, _, _, runner = self.send()
        self.assertIsInstance(code, errors.PreconditionError)
        self.assertIn("atom-restore install", str(code))
        self.assertFalse(runner.calls)

    def test_no_enrolled_disk_connected(self):
        runner = FakeRunner(rules(lsblk=(0, lsblk_luks(("/dev/sdc2", OTHER_LUKS)), "")))
        code, _, _, runner = self.send(runner)
        self.assertIsInstance(code, errors.PreconditionError)
        self.assertEqual(code.exit_code, 3)
        self.assertIn("no enrolled backup disk is connected (enrolled: disk-a)", str(code))
        self.assertFalse(runner.mutating_calls())

    def test_the_timer_finds_no_disk_and_says_nothing(self):
        runner = FakeRunner(rules(lsblk=(0, lsblk_luks(("/dev/sdc2", OTHER_LUKS)), "")))
        code, out, err, runner = self.send(runner, None, "--if-connected")  # 5.5, section 8
        self.assertEqual((code, out, err), (0, "", ""))
        self.assertFalse(runner.mutating_calls())
        self.assertFalse(os.path.exists(self.state_path))

    def test_the_timer_on_a_machine_without_an_enrolled_disk_is_not_a_failure(self):
        code, out, _, runner = self.send(None, config.Config(user="pedro"), "--if-connected")
        self.assertEqual((code, out), (0, ""))
        self.assertFalse(runner.calls)

    def test_the_timer_with_the_disk_plugged_in_backs_up(self):
        code, out, _, _ = self.send(None, None, "--if-connected")
        self.assertEqual(code, 0)
        self.assertIn("disk-a: done, safe to unplug", out)

    def test_the_profile_waits_for_the_lock(self):
        profile = cli.build_parser().parse_args(["send"]).profile
        self.assertIs(profile, cli.SEND)
        self.assertEqual((profile["preflight"], profile["lock"], profile["lock_wait"]), (True, True, 600))


class SavepointTests(SendWorld):
    """5.9: savepoints go to the disk with the mirror, and those removed since the last send leave it."""

    def disk_savepoint(self, stamp):
        for sv in ("home", "var"):
            self.mkdir("%s/bazzite_%s/%s-savepoint.%s" % (MOUNT, sv, sv, stamp))

    def test_savepoints_removed_here_are_removed_from_the_disk_first(self):
        self.disk_savepoint("20261101T1000")
        self.put("/var/lib/atom-restore/state.json", json.dumps({"format": 2, "local": {}, "targets": {
            LUKS: {"savepoints_to_remove": ["20261101T1000", "20261105T0900"]}}}))  # the second is already gone
        _, out, _, runner = self.send()
        self.assertIn("removed %s/bazzite_home/home-savepoint.20261101T1000 from the disk" % MOUNT, out)  # in the journal
        calls = runner.mutating_calls()
        deletes = [c for c in calls if c[:3] == ["btrfs", "subvolume", "delete"]]
        self.assertEqual(deletes, [["btrfs", "subvolume", "delete", MOUNT + "/bazzite_home/home-savepoint.20261101T1000"],
                                   ["btrfs", "subvolume", "delete", MOUNT + "/bazzite_var/var-savepoint.20261101T1000"]])
        self.assertLess(calls.index(["mount", "-o", "remount,rw", MOUNT]), calls.index(deletes[0]))
        self.assertLess(calls.index(deletes[-1]), calls.index(["btrbk", "-c", CONF, "clean"]))
        self.assertEqual(self.state()[LUKS]["savepoints_to_remove"], [])

    def test_a_failed_send_keeps_the_removals_for_the_next(self):
        self.put("/var/lib/atom-restore/state.json", json.dumps({"format": 2, "local": {}, "targets": {
            LUKS: {"savepoints_to_remove": ["20261101T1000"]}}}))
        self.send(FakeRunner(rules(run=(1, "", "boom"))))
        self.assertEqual(self.state()[LUKS]["savepoints_to_remove"], ["20261101T1000"])

    def test_the_savepoints_on_the_disk_are_recorded(self):
        self.disk_savepoint("20261118T0800")
        self.mkdir(MOUNT + "/bazzite_home/home.20261120T0900")  # a mirror snapshot is not one
        self.send()
        self.assertEqual(self.state()[LUKS]["savepoints"], ["20261118T0800"])

    def test_the_recipe_and_the_manifests_of_the_savepoints_on_the_disk_go_to_it(self):
        self.disk_savepoint("20261118T0800")
        local = "/var/lib/atom-restore/manifests/home-savepoint.%s.txt"
        self.put(local % "20261118T0800", "## atom-restore manifest 1\nkept\n")
        self.put(local % "20261120T1200", "not on the disk yet\n")  # its savepoint goes with the next send
        self.put(MOUNT + "/atom-restore/manifests/home-savepoint.20261001T0800.txt", "removed savepoint\n")
        self.send()
        there = MOUNT + "/atom-restore/manifests/"
        self.assertEqual(os.listdir(self.path(there)), ["home-savepoint.20261118T0800.txt"])
        self.assertEqual(self.read(there + "home-savepoint.20261118T0800.txt"), "## atom-restore manifest 1\nkept\n")
        recipe = self.read(MOUNT + "/atom-restore/manifest.sh")
        self.assertTrue(recipe.startswith("#!/bin/sh\n") and "sha256sum" in recipe and "getfattr" in recipe, recipe)

    def test_the_labels_go_to_the_disk(self):
        self.put("/var/lib/atom-restore/savepoints.json", '{"format": 2, "savepoints": {"20261118T0800": "x"}}')
        self.send()
        self.assertEqual(self.read(MOUNT + "/atom-restore/savepoints.json"), '{"format": 2, "savepoints": {"20261118T0800": "x"}}')


class DryRunTests(SendWorld):
    def test_prints_the_commands_and_changes_nothing(self):
        runner = FakeRunner(rules(), dry_run=True)
        code, out, _, runner = self.send(runner)
        self.assertEqual(code, 0)
        self.assertIn("disk-a (LUKS %s) is connected as %s" % (LUKS, DEVICE), out)
        self.assertIn("cryptsetup open --key-file %s %s atom-restore-target" % (KEY, DEVICE), out)
        self.assertIn("btrbk -c %s run mirror" % CONF, out)
        self.assertIn("btrbk -c %s resume savepoint" % CONF, out)
        self.assertIn("dry run: nothing was changed", out)
        self.assertFalse(runner.mutating_calls())
        self.assertFalse(os.path.exists(self.state_path))


class StaleTests(SendWorld):
    """T-plug: a disk pulled out in the middle of a transfer leaves a mount and a mapping; the next run cleans up."""

    class Closing(FakeRunner):
        """`cryptsetup close` makes the mapping go away, as it does on the system."""

        def _spawn(self, argv, *, input, text, timeout):
            if argv[:2] == ["cryptsetup", "close"] and self.mapper_file:
                os.remove(self.mapper_file)
            return super()._spawn(argv, input=input, text=text, timeout=timeout)

    def leftovers(self, mounted=True):
        mapper = self.put("/dev/mapper/atom-restore-target")
        runner = self.Closing(rules(mounted=(0 if mounted else 1, "", "")))
        runner.mapper_file = mapper
        return runner

    def test_a_mount_and_a_mapping_of_an_earlier_run_are_released_first(self):
        runner = self.leftovers()
        with self.assertLogs("atom-restore", "WARNING") as logs:
            code, _, _, runner = self.send(runner)
        self.assertEqual(code, 0)
        self.assertIn("an earlier send left", logs.output[0])
        self.assertEqual(runner.mutating_calls()[:2], [["umount", MOUNT], ["cryptsetup", "close", "atom-restore-target"]])
        self.assertEqual(runner.mutating_calls()[2][:2], ["cryptsetup", "open"])  # then the normal run

    def test_only_a_mapping_is_enough(self):
        runner = self.leftovers(mounted=False)
        with self.assertLogs("atom-restore", "WARNING"):
            code, _, _, runner = self.send(runner)
        self.assertEqual(code, 0)
        self.assertEqual(runner.mutating_calls()[0], ["cryptsetup", "close", "atom-restore-target"])

    def test_a_mapping_that_will_not_close_is_said_with_the_commands_to_run(self):
        self.put("/dev/mapper/atom-restore-target")
        runner = FakeRunner(rules(mounted=(1, "", ""), close=(5, "", "in use")))
        with self.assertLogs("atom-restore", "WARNING"):
            code, _, _, runner = self.send(runner)
        self.assertIsInstance(code, errors.Failure)
        self.assertIn("cryptsetup close atom-restore-target", str(code))
        self.assertFalse([c for c in runner.mutating_calls() if c[:2] == ["cryptsetup", "open"]])

    def test_nothing_is_released_when_nothing_was_left(self):
        _, _, _, runner = self.send()
        self.assertEqual(runner.mutating_calls()[0][:2], ["cryptsetup", "open"])


if __name__ == "__main__":
    unittest.main()


class TimerOffTests(SendWorld):
    """ADR-0142: a `send` a person runs says that nothing sends by itself; one the timer or udev runs does not."""

    OFF = (["systemctl", "is-enabled"], 1, "disabled\n", "")

    def test_a_person_is_told_and_the_timer_run_is_not(self):
        for argv, told in (((), True), (("--if-connected",), False)):
            code, _, err, _ = self.send(FakeRunner([self.OFF] + rules()), None, *argv)
            self.assertEqual(code, 0)
            self.assertEqual("atom-restore-send.timer is not enabled" in err, told, argv)

    def test_nothing_is_said_when_the_timer_runs(self):
        self.assertNotIn("atom-restore-send.timer is not", self.send()[2])
