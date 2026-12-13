import contextlib
import io
import json
import os
import stat
import sys
import unittest
from unittest import mock

import helpers
from helpers import GIB, FakeRunner, FakeStdin, lsblk_out, node
from smartsnap import blockdev, cli, config, disk, errors, parsers, render, state, target

DEVICE = "/dev/sdb2"
LUKS = "0e1c2d3f-4a5b-6c7d-8e9f-a0b1c2d3e4f5"
BTRFS = "1f2e3d4c-5b6a-7988-97a6-b5c4d3e2f101"
PASSPHRASE = "correct horse battery staple"
PHRASE = "932 GiB WDC WD10EZEX-00"


GOOD_TREE = lsblk_out(node(DEVICE, size=int(931.5 * GIB), fstype="ntfs", label="Old", uuid="AB12CD34"))
INVERSE = lsblk_out(node(DEVICE, size=int(931.5 * GIB), children=[
    node("/dev/sdb", "disk", int(931.5 * GIB), model="WDC WD10EZEX-00")]))
SYSTEM_SOURCE = lsblk_out(node("/dev/mapper/luks-sys", "crypt", children=[node("/dev/nvme0n1p6", "part")]))


def rules(**over):
    r = {
        "tree": (0, GOOD_TREE, ""),
        "inverse": (0, INVERSE, ""),
        "sys": (0, SYSTEM_SOURCE, ""),
        "source": (0, "/dev/mapper/luks-sys[/root]\n", ""),
        "luksformat": (0, "", ""),
        "uuid": (0, LUKS + "\n", ""),
        "addkey": (0, "", ""),
        "open": (0, "", ""),
        "mkfs": (0, "", ""),
        "mount": (0, "", ""),
        "btrfsuuid": (0, BTRFS + "\n", ""),
    }
    r.update(over)
    return [
        (["findmnt", "-n", "-o", "SOURCE", "-M"], *r["source"]),
        (["findmnt", "-n", "-o", "UUID", "-M"], *r["btrfsuuid"]),
        (["lsblk", "-J", "-b", "-o", blockdev.LSBLK_COLUMNS, "-s", "--", "/dev/mapper/luks-sys"], *r["sys"]),
        (["lsblk", "-J", "-b", "-o", blockdev.LSBLK_COLUMNS, "-s", "--", DEVICE], *r["inverse"]),
        (["lsblk", "-J", "-b", "-o", blockdev.LSBLK_COLUMNS, "--", DEVICE], *r["tree"]),
        (["cryptsetup", "luksFormat"], *r["luksformat"]),
        (["cryptsetup", "luksUUID"], *r["uuid"]),
        (["cryptsetup", "luksAddKey"], *r["addkey"]),
        (["cryptsetup", "open"], *r["open"]),
        (["cryptsetup", "close"], 0, "", ""),
        (["mkfs.btrfs"], *r["mkfs"]),
        (["mount"], *r["mount"]),
        (["umount"], 0, "", ""),
        (["udevadm", "control", "--reload"], 0, "", ""),
        (["systemctl", "is-enabled", render.SEND_TIMER], 0, "enabled\n", ""),
        (["systemctl", "is-active", render.SEND_TIMER], 0, "active\n", ""),
    ]


class World(helpers.World):
    def setUp(self):
        super().setUp()
        self.config_path = self.put("/etc/atom-restore/config.json", helpers.config_json(user="pedro"))
        self.runner = FakeRunner(rules())

    def ctx(self, cfg=None, runner=None):
        return self.make_ctx(runner or self.runner, cfg or config.Config(user="pedro"), hostname="bazzite",
                             config_path=self.config_path)

    def args(self, *extra):
        return cli.build_parser().parse_args(["disk", "enroll", DEVICE] + list(extra))

    def passphrase_file(self, text=PASSPHRASE, mode=0o600):
        return self.put("/pass", text, mode)

    def enroll(self, *extra, stdin_text=PHRASE + "\n", runner=None, passphrase=True, cfg=None):
        """(exit code or the error raised, what was printed)"""
        extra = list(extra) + (["--passphrase-file", self.passphrase_file()] if passphrase else [])
        result = helpers.call(disk.cmd_disk_enroll, self.ctx(cfg=cfg, runner=runner), self.args(*extra),
                              stdin=FakeStdin(False, stdin_text))
        return result.code, result.out

    def mutating(self, runner=None):
        return (runner or self.runner).mutating_calls()


class PlanTests(World):
    def plan(self, **kw):
        return disk.plan_enroll(self.ctx(**kw), DEVICE, None)

    def test_the_phrase_is_the_size_and_the_model_of_the_disk(self):
        p = self.plan()
        self.assertEqual((p.size_text, p.model, p.phrase), ("932 GiB", "WDC WD10EZEX-00", PHRASE))

    def test_a_disk_without_a_model_needs_only_the_size(self):
        small = lsblk_out(node(DEVICE, size=2 * GIB))
        self.runner = FakeRunner(rules(tree=(0, small, ""), inverse=(0, small, "")))
        self.assertEqual(self.plan().phrase, "2.0 GiB")

    def test_planning_touches_nothing(self):
        self.plan()
        self.assertFalse(self.mutating())

    def test_not_a_block_device(self):
        self.runner = FakeRunner(rules(tree=(32, "", "lsblk: /dev/sdb2: not a block device")))
        with self.assertRaises(errors.Failure) as cm:
            self.plan()
        self.assertIn("not a block device", str(cm.exception))

    def test_a_mounted_partition_is_refused(self):
        tree = lsblk_out(node(DEVICE, fstype="ntfs", mounts=["/run/media/pedro/Old"]))
        self.runner = FakeRunner(rules(tree=(0, tree, "")))
        with self.assertRaises(errors.PreconditionError) as cm:
            self.plan()
        self.assertIn("mounted", str(cm.exception))
        self.assertIn("/run/media/pedro/Old", str(cm.exception))

    def test_a_mounted_child_of_a_disk_is_refused(self):
        tree = lsblk_out(node("/dev/sdb", "disk", children=[node("/dev/sdb1", mounts=["/mnt/x"]), node("/dev/sdb2")]))
        self.runner = FakeRunner(rules(tree=(0, tree, "")))
        with self.assertRaises(errors.PreconditionError):
            disk.plan_enroll(self.ctx(), DEVICE, None)

    def test_an_open_encrypted_device_is_refused(self):
        tree = lsblk_out(node(DEVICE, fstype="crypto_LUKS", children=[node("/dev/mapper/old", "crypt")]))
        self.runner = FakeRunner(rules(tree=(0, tree, "")))
        with self.assertRaises(errors.PreconditionError) as cm:
            self.plan()
        self.assertIn("close it first", str(cm.exception))

    def test_the_system_disk_is_refused(self):
        sys_tree = lsblk_out(node("/dev/mapper/luks-sys", "crypt", children=[node(DEVICE, "part")]))
        self.runner = FakeRunner(rules(sys=(0, sys_tree, "")))
        with self.assertRaises(errors.PreconditionError) as cm:
            self.plan()
        self.assertIn("running system stands on", str(cm.exception))

    def test_an_already_enrolled_disk_is_refused(self):
        tree = lsblk_out(node(DEVICE, fstype="crypto_LUKS", uuid=LUKS.upper()))
        self.runner = FakeRunner(rules(tree=(0, tree, "")))
        cfg = config.Config(targets=[config.Target(LUKS, BTRFS, "disk-a")])
        with self.assertRaises(errors.PreconditionError) as cm:
            self.plan(cfg=cfg)
        self.assertIn("already an enrolled backup disk", str(cm.exception))

    def test_a_name_in_use_is_refused_before_anything_happens(self):
        cfg = config.Config(targets=[config.Target("11111111-2222-3333-4444-555555555555", BTRFS, "mine")])
        with self.assertRaises(errors.PreconditionError):
            disk.plan_enroll(self.ctx(cfg=cfg), DEVICE, "mine")

    def test_every_reason_is_listed(self):
        tree = lsblk_out(node(DEVICE, mounts=["/mnt/x"], children=[node("/dev/mapper/o", "crypt")]))
        sys_tree = lsblk_out(node("/dev/mapper/luks-sys", "crypt", children=[node(DEVICE)]))
        self.runner = FakeRunner(rules(tree=(0, tree, ""), sys=(0, sys_tree, "")))
        with self.assertRaises(errors.PreconditionError) as cm:
            self.plan()
        self.assertEqual(str(cm.exception).count("\n  "), 3)

    def test_a_symlink_to_the_device_is_resolved(self):
        link = os.path.join(self.root, "disk-link")
        os.symlink(DEVICE, link)
        self.assertEqual(disk.plan_enroll(self.ctx(), link, None).device, os.path.realpath(link))


class DryRunTests(World):
    def test_prints_what_is_there_and_what_would_run_and_asks_nothing(self):
        runner = FakeRunner(rules(), dry_run=True)
        code, out = self.enroll(runner=runner, stdin_text="", passphrase=False)
        self.assertEqual(code, 0)
        self.assertIn("932 GiB WDC WD10EZEX-00", out)
        self.assertIn("all of it will be destroyed", out)
        self.assertIn("ntfs", out)
        self.assertIn("cryptsetup luksFormat --type luks2", out)
        self.assertIn("dry run: nothing was changed", out)
        self.assertNotIn("type exactly", out)

    def test_nothing_is_written_or_run(self):
        runner = FakeRunner(rules(), dry_run=True)
        self.enroll(runner=runner, passphrase=False)
        self.assertFalse(self.mutating(runner))
        self.assertFalse(os.path.exists(self.path(target.KEYS_DIR)))
        self.assertFalse(os.path.exists(self.path(render.UDEV_RULE_PATH)))


class ConfirmationTests(World):
    def test_a_wrong_answer_changes_nothing(self):
        for typed in ("", "yes\n", "932 GiB\n", PHRASE.lower() + "\n", PHRASE + " \nx\n"[:0] + "x\n"):
            self.runner = FakeRunner(rules())
            exc, out = self.enroll(stdin_text=typed)
            self.assertIsInstance(exc, errors.Declined, repr(typed))
            self.assertEqual(exc.exit_code, 4)
            self.assertFalse(self.mutating(), repr(typed))

    def test_the_prompt_names_the_phrase(self):
        _, out = self.enroll(stdin_text="no\n")
        self.assertIn("type exactly: " + PHRASE, out)

    def test_there_is_no_flag_that_answers_for_the_person(self):
        with self.assertRaises(SystemExit):
            with contextlib.redirect_stderr(io.StringIO()):
                cli.build_parser().parse_args(["disk", "enroll", DEVICE, "--yes"])

    def test_no_input_at_all_is_a_refusal(self):
        exc, _ = self.enroll(stdin_text="")
        self.assertIsInstance(exc, errors.Declined)


class PassphraseTests(World):
    def read(self, *extra, tty=False, typed=()):
        args = self.args(*extra)
        with mock.patch.object(sys, "stdin", FakeStdin(tty)), mock.patch.object(target.getpass, "getpass", side_effect=list(typed)):
            return target.read_passphrase(args)

    def test_from_a_private_file_without_the_final_newline(self):
        self.assertEqual(self.read("--passphrase-file", self.passphrase_file(PASSPHRASE + "\n")), PASSPHRASE)

    def test_a_file_others_can_read_is_refused(self):
        for mode in (0o644, 0o640, 0o604):
            with self.assertRaises(errors.Failure, msg=oct(mode)):
                self.read("--passphrase-file", self.passphrase_file(mode=mode))

    def test_too_short(self):
        with self.assertRaises(errors.Failure) as cm:
            self.read("--passphrase-file", self.passphrase_file("short"))
        self.assertIn("at least 8", str(cm.exception))

    def test_typed_twice_on_a_terminal(self):
        self.assertEqual(self.read(tty=True, typed=[PASSPHRASE, PASSPHRASE]), PASSPHRASE)

    def test_two_different_entries(self):
        with self.assertRaises(errors.Failure) as cm:
            self.read(tty=True, typed=[PASSPHRASE, PASSPHRASE + "x"])
        self.assertIn("differ", str(cm.exception))

    def test_no_terminal_and_no_file(self):
        with self.assertRaises(errors.PreconditionError):
            self.read(tty=False)

    def test_missing_file(self):
        with self.assertRaises(errors.Failure):
            self.read("--passphrase-file", os.path.join(self.root, "nope"))


class ExecutionTests(World):
    def run_ok(self):
        code, out = self.enroll()
        self.assertEqual(code, 0, out)
        return out

    def commands(self):
        return [c for c in self.mutating()]

    def test_the_commands_in_order(self):
        self.run_ok()
        names = [(c[0], c[1]) for c in self.commands()]
        self.assertEqual(names, [("cryptsetup", "luksFormat"), ("cryptsetup", "luksAddKey"), ("cryptsetup", "open"),
                                 ("mkfs.btrfs", "-q"), ("mount", "-o"), ("udevadm", "control"),
                                 ("umount", disk.ENROLL_MOUNT), ("cryptsetup", "close")])

    def test_the_passphrase_goes_through_stdin_and_never_into_a_command_line(self):
        self.run_ok()
        for argv, _ in self.runner.calls:
            self.assertNotIn(PASSPHRASE, " ".join(argv))
        given = {tuple(c[:2]): i for (c, _), i in zip(self.runner.calls, self.runner.inputs) if i}
        self.assertEqual(given, {("cryptsetup", "luksFormat"): PASSPHRASE, ("cryptsetup", "luksAddKey"): PASSPHRASE})

    def test_luks2_with_the_label_and_batch_mode(self):
        self.run_ok()
        fmt = self.commands()[0]
        self.assertEqual(fmt, ["cryptsetup", "luksFormat", "--type", "luks2", "--label", "atom-restore-backup",
                               "--batch-mode", "--key-file=-", DEVICE])

    def test_the_key_file(self):
        self.run_ok()
        key = self.path(os.path.join(target.KEYS_DIR, LUKS + ".key"))
        self.assertEqual(stat.S_IMODE(os.stat(key).st_mode), 0o400)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.dirname(key)).st_mode), 0o700)
        with open(key, "rb") as fh:
            self.assertEqual(len(fh.read()), 64)
        add = self.commands()[1]
        self.assertEqual(add, ["cryptsetup", "luksAddKey", "--key-file=-", DEVICE, os.path.join(target.KEYS_DIR, LUKS + ".key")])

    def test_the_disk_is_opened_with_the_key_file_not_the_passphrase(self):
        self.run_ok()
        self.assertEqual(self.commands()[2], ["cryptsetup", "open", "--key-file", os.path.join(target.KEYS_DIR, LUKS + ".key"),
                                              DEVICE, disk.ENROLL_MAPPING])

    def test_filesystem_and_mount(self):
        self.run_ok()
        self.assertEqual(self.commands()[3], ["mkfs.btrfs", "-q", "-L", "atom-restore-backup", "/dev/mapper/atom-restore-enroll"])
        self.assertEqual(self.commands()[4], ["mount", "-o", "compress=zstd:3,noatime", "/dev/mapper/atom-restore-enroll",
                                              disk.ENROLL_MOUNT])

    def test_the_layout_marker_and_readme_on_the_disk(self):
        self.run_ok()
        mnt = self.path(disk.ENROLL_MOUNT)
        self.assertEqual(sorted(os.listdir(mnt)), [".atom-restore-target", "README.txt", "atom-restore", "bazzite_home", "bazzite_var"])
        with open(os.path.join(mnt, target.MARKER)) as fh:
            m = json.load(fh)
        self.assertEqual((m["target_id"], m["luks_uuid"], m["btrfs_uuid"], m["name"], m["tool"], m["format"]),
                         (LUKS, LUKS, BTRFS, "disk-" + LUKS.replace("-", "")[:8], "atom-restore", 1))
        self.assertEqual(m["created"], "2026-11-15T10:00:00Z")
        with open(os.path.join(mnt, "README.txt")) as fh:
            text = fh.read()
        self.assertEqual(text, target.readme_text(config.Config(user="pedro"), LUKS, "disk-" + LUKS.replace("-", "")[:8]))  # E.22
        self.assertIn("(put the name of one of them in place of home.<time>)", text)  # an empty disk has none yet
        self.assertIn("It has to boot\n   the same image as the old system", text)  # enroll takes no capture (E.22)

    def test_the_configuration_and_the_udev_rule(self):
        self.run_ok()
        cfg = config.load_config(self.config_path)
        self.assertEqual([(t.luks_uuid, t.btrfs_uuid, t.name) for t in cfg.targets],
                         [(LUKS, BTRFS, "disk-" + LUKS.replace("-", "")[:8])])
        self.assertEqual(cfg.user, "pedro")  # what was there is kept
        with open(self.path(render.UDEV_RULE_PATH)) as fh:
            rule = fh.read()
        self.assertIn('ENV{ID_FS_UUID}=="%s"' % LUKS, rule)
        self.assertIn(["udevadm", "control", "--reload"], self.commands())

    def test_a_given_name(self):
        code, _ = self.enroll("--name", "cabinet")
        self.assertEqual(code, 0)
        self.assertEqual(config.load_config(self.config_path).targets[0].name, "cabinet")

    def test_unmounted_and_closed_at_the_end_in_that_order(self):
        self.run_ok()
        tail = self.commands()[-2:]
        self.assertEqual(tail, [["umount", disk.ENROLL_MOUNT], ["cryptsetup", "close", disk.ENROLL_MAPPING]])

    def test_the_summary_tells_what_to_keep(self):
        out = self.run_ok()
        self.assertIn("luksHeaderBackup", out)
        self.assertIn("passphrase", out)
        self.assertIn("is lost with it", out)

    def test_the_mapping_name_in_use_stops_before_formatting(self):
        os.makedirs(self.path("/dev/mapper"))
        open(self.path("/dev/mapper/" + disk.ENROLL_MAPPING), "w").close()
        exc, _ = self.enroll()
        self.assertIsInstance(exc, errors.PreconditionError)
        self.assertFalse(self.mutating())

    def test_a_duplicate_name_found_late_stops_before_the_key_file(self):
        cfg = config.Config(user="pedro", targets=[config.Target("11111111-2222-3333-4444-555555555555", BTRFS,
                                                                   "disk-" + LUKS.replace("-", "")[:8])])
        exc, _ = self.enroll(cfg=cfg)
        self.assertIsInstance(exc, errors.Failure)
        self.assertFalse(os.path.exists(self.path(target.KEYS_DIR + "/" + LUKS + ".key")))


class FailureTests(World):
    def fail_at(self, **over):
        self.runner = FakeRunner(rules(**over))
        return self.enroll()

    def test_failing_to_format_changes_nothing_and_says_so_plainly(self):
        exc, _ = self.fail_at(luksformat=(1, "", "cryptsetup: device is busy"))
        self.assertIsInstance(exc, errors.Failure)
        self.assertIn("device is busy", str(exc))
        self.assertNotIn("State:", str(exc))  # nothing happened to the disk
        self.assertFalse(os.path.exists(self.path(target.KEYS_DIR)))
        self.assertEqual([c[:2] for c in self.mutating()], [["cryptsetup", "luksFormat"]])

    def test_failing_after_formatting_says_what_state_the_disk_is_in(self):
        exc, _ = self.fail_at(addkey=(1, "", "cryptsetup: no free key slot"))
        self.assertIn("no free key slot", str(exc))
        self.assertIn("State: the disk is a LUKS container (UUID %s)" % LUKS, str(exc))
        self.assertIn(os.path.join(target.KEYS_DIR, LUKS + ".key"), str(exc))

    def test_failing_to_make_the_filesystem_closes_the_device(self):
        exc, _ = self.fail_at(mkfs=(1, "", "mkfs.btrfs: error"))
        self.assertIsInstance(exc, errors.Failure)
        self.assertEqual(self.mutating()[-1], ["cryptsetup", "close", disk.ENROLL_MAPPING])
        self.assertNotIn(["umount", disk.ENROLL_MOUNT], self.mutating())  # it was never mounted

    def test_failing_to_mount_closes_the_device(self):
        self.fail_at(mount=(32, "", "mount: wrong fs type"))
        self.assertEqual(self.mutating()[-1], ["cryptsetup", "close", disk.ENROLL_MAPPING])
        self.assertNotIn(["umount", disk.ENROLL_MOUNT], self.mutating())

    def test_failing_after_the_layout_unmounts_closes_and_says_how_to_record_it(self):
        # a config that makes the write fail: the target name is taken by an entry the file already holds
        with open(self.config_path, "w") as fh:
            fh.write(helpers.config_json(user="pedro", target=[{
                "luks_uuid": "11111111-2222-3333-4444-555555555555", "btrfs_uuid": BTRFS,
                "name": "disk-%s" % LUKS.replace("-", "")[:8]}]))
        self.runner = FakeRunner(rules())
        cfg = config.load_config(self.config_path)
        cfg.targets = []  # the in-memory config does not know the entry; the file does
        exc, _ = self.enroll(cfg=cfg)
        self.assertIsInstance(exc, errors.Failure)
        self.assertIn("State: the disk is encrypted and formatted", str(exc))
        self.assertIn("run `sudo atom-restore disk adopt %s` to record it" % DEVICE, str(exc))
        self.assertEqual(self.mutating()[-2:], [["umount", disk.ENROLL_MOUNT], ["cryptsetup", "close", disk.ENROLL_MAPPING]])

    def test_failing_after_the_config_was_written_does_not_claim_it_was_not(self):
        os.makedirs(self.path("/etc/udev"))
        open(self.path(render.UDEV_RULE_PATH.rsplit("/", 1)[0]), "w").close()  # a file where the directory should be
        exc, _ = self.enroll()
        self.assertIsInstance(exc, errors.Failure)
        self.assertIn("recorded in %s" % self.config_path, str(exc))
        self.assertIn("run `sudo atom-restore install`", str(exc))
        self.assertNotIn("not recorded", str(exc))
        self.assertEqual(config.load_config(self.config_path).targets[0].luks_uuid, LUKS)  # it really is recorded
        self.assertEqual(self.mutating()[-2:], [["umount", disk.ENROLL_MOUNT], ["cryptsetup", "close", disk.ENROLL_MAPPING]])

    def test_a_bad_uuid_from_cryptsetup_is_not_used(self):
        exc, _ = self.fail_at(uuid=(0, "not-a-uuid\n", ""))
        self.assertIn("no usable UUID", str(exc))
        self.assertFalse(os.path.exists(self.path(target.KEYS_DIR)))

    def test_a_failing_cleanup_does_not_hide_the_real_error(self):
        runner = FakeRunner([(["cryptsetup", "close"], 1, "", "close failed")] + rules(mkfs=(1, "", "mkfs.btrfs: the real error")))
        with self.assertLogs("atom-restore", "WARNING") as logs:
            exc, _ = self.enroll(runner=runner)
        self.assertIn("the real error", str(exc))
        self.assertIn("close failed", logs.output[0])

    def test_the_passphrase_is_checked_before_anything_changes(self):
        exc, _ = self.enroll(passphrase=False)  # no terminal, no file
        self.assertIsInstance(exc, errors.PreconditionError)
        self.assertFalse(self.mutating())


class ListTests(World):
    def run_list(self, cfg, lsblk_out_text, state=None):
        runner = FakeRunner([(["lsblk", "-J", "-o"], 0, lsblk_out_text, "")])
        if state:
            path = self.path("/var/lib/atom-restore/state.json")
            os.makedirs(os.path.dirname(path))
            with open(path, "w") as fh:
                json.dump(state, fh)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            disk.cmd_disk_list(self.ctx(cfg=cfg, runner=runner), None)
        return out.getvalue()

    def test_nothing_enrolled(self):
        self.assertIn("no backup disk is enrolled", self.run_list(config.Config(), lsblk_out()))

    def test_connected_and_not_connected(self):
        other = "99999999-8888-7777-6666-555555555555"
        cfg = config.Config(targets=[config.Target(LUKS, BTRFS, "disk-a"), config.Target(other, BTRFS, "disk-b")])
        text = self.run_list(cfg, lsblk_out(node(DEVICE, fstype="crypto_LUKS", uuid=LUKS.upper())))
        lines = {l.split()[0]: l for l in text.splitlines()}
        self.assertIn("connected as /dev/sdb2", lines["disk-a"])
        self.assertIn("not connected", lines["disk-b"])
        self.assertIn("last backup: never", lines["disk-a"])

    def test_last_backup_and_free_space_from_the_state(self):
        cfg = config.Config(targets=[config.Target(LUKS, BTRFS, "disk-a")])
        state = {"format": 2, "local": {}, "targets": {LUKS: {"last_success": "2026-11-14T10:00:00Z", "free_bytes": 500 * GIB}}}
        text = self.run_list(cfg, lsblk_out(), state)
        self.assertIn("last backup: 2026-11-14T10:00:00Z, 500 GiB free", text)

    def test_profiles(self):
        self.assertIs(cli.build_parser().parse_args(["disk", "list"]).profile, cli.READS)
        self.assertIs(cli.build_parser().parse_args(["disk", "enroll", DEVICE]).profile, cli.CHANGES)


class ParserTests(helpers.TestCase):
    def test_lsblk_fields_for_disks(self):
        entries = parsers.parse_lsblk(GOOD_TREE)
        self.assertEqual((entries[0]["path"], entries[0]["type"], entries[0]["tran"]), (DEVICE, "part", "usb"))


if __name__ == "__main__":
    unittest.main()


class RemoveTests(World):
    """5.2 `disk remove`: the entry, the rule line, the key file and the state entry go; the disk is not touched."""
    OTHER = "11111111-2222-3333-4444-555555555555"

    def setUp(self):
        super().setUp()
        with open(self.config_path, "w") as fh:
            fh.write(helpers.config_json(user="pedro", target=[
                {"luks_uuid": LUKS, "btrfs_uuid": BTRFS, "name": "old-part"},
                {"luks_uuid": self.OTHER, "btrfs_uuid": BTRFS, "name": "new-part"}]))
        self.put(target.key_path(LUKS), "key")
        self.put(target.key_path(self.OTHER), "key")
        self.put(state.STATE_PATH, json.dumps({"format": state.STATE_FORMAT, "local": {},
                                               "targets": {LUKS: {"name": "old-part"}, self.OTHER: {"name": "new-part"}}}))
        self.runner = FakeRunner([(["udevadm", "control", "--reload"], 0, "", "")])

    def config_text(self):
        with open(self.config_path) as fh:
            return fh.read()

    def remove(self, name, typed, dry_run=False):
        runner = FakeRunner(self.runner.rules, dry_run=dry_run) if dry_run else self.runner
        args = cli.build_parser().parse_args(["disk", "remove", name])
        out = helpers.call(disk.cmd_disk_remove, self.ctx(config.load_config(self.config_path), runner), args,
                           stdin=FakeStdin(typed is not None, (typed or "") + "\n"))
        return out, runner

    def test_everything_of_the_disk_here_goes_and_the_rest_stays(self):
        out, runner = self.remove("old-part", "y")
        self.assertEqual(out.code, 0, out)
        cfg = config.load_config(self.config_path)
        self.assertEqual(([(t.luks_uuid, t.name) for t in cfg.targets], cfg.user), ([(self.OTHER, "new-part")], "pedro"))
        rule = self.read(render.UDEV_RULE_PATH)
        self.assertNotIn(LUKS, rule)
        self.assertIn(self.OTHER, rule)
        self.assertFalse(self.exists(target.key_path(LUKS)))
        self.assertTrue(self.exists(target.key_path(self.OTHER)))
        self.assertEqual(sorted(json.loads(self.read(state.STATE_PATH))["targets"]), [self.OTHER])
        self.assertEqual(runner.mutating_calls(), [["udevadm", "control", "--reload"]])  # nothing on any disk
        self.assertIn("Not touched: the disk, its LUKS header and every backup on it", out.out)

    def test_by_luks_uuid_and_the_last_disk(self):
        self.runner.rules += [(("systemctl", "is-enabled", t), 1, "disabled\n", "") for t in (render.SEND_TIMER, render.CHECK_TIMER)]
        self.remove("new-part", "y")
        out, _ = self.remove(LUKS.upper(), "y")
        self.assertEqual(out.code, 0, out)
        self.assertEqual(config.load_config(self.config_path).targets, [])
        self.assertIn("No backup disk is enrolled now", out.out)
        self.assertIn("# No backup disk is enrolled yet.", self.read(render.UDEV_RULE_PATH))

    def last_disk_removed(self, answer, enabled=True):
        self.remove("new-part", "y")
        self.runner.rules += [(("systemctl", "is-enabled", t), 0 if enabled else 1, "enabled\n" if enabled else "disabled\n", "")
                              for t in (render.SEND_TIMER, render.CHECK_TIMER)]
        self.runner.rules.append((("systemctl", "disable", "--now", render.SEND_TIMER, render.CHECK_TIMER), 0, "", ""))
        args = cli.build_parser().parse_args(["disk", "remove", "old-part"])
        return helpers.call(disk.cmd_disk_remove, self.ctx(config.load_config(self.config_path), self.runner), args,
                            stdin=FakeStdin(True, "y\n%s\n" % answer))

    def test_with_the_last_disk_gone_the_timers_are_stopped_when_the_person_says_so(self):
        out = self.last_disk_removed("y")
        self.assertEqual(out.code, 0, out)
        self.assertIn(["systemctl", "disable", "--now", render.SEND_TIMER, render.CHECK_TIMER], self.runner.mutating_calls())
        self.assertIn("install` turns them on again", out.out)

    def test_the_timers_stay_when_declined_when_not_enabled_or_when_a_disk_is_left(self):
        self.last_disk_removed("n")
        self.assertNotIn("disable", [c[1] for c in self.runner.mutating_calls() if c[0] == "systemctl"])
        self.setUp()
        self.last_disk_removed("y", enabled=False)
        self.assertEqual([c for c in self.runner.mutating_calls() if c[0] == "systemctl"], [])
        self.setUp()
        out, runner = self.remove("old-part", "y")  # new-part is left
        self.assertEqual([c for c in runner.mutating_calls() if c[0] == "systemctl"], [])

    def test_no_an_empty_answer_or_no_terminal_changes_nothing(self):
        before = self.config_text()
        for typed in ("n", "old-part", "", None):
            out, runner = self.remove("old-part", typed)
            self.assertIsInstance(out.code, errors.Declined, typed)
            self.assertEqual(self.config_text(), before)
            self.assertTrue(self.exists(target.key_path(LUKS)))
            self.assertEqual(runner.mutating_calls(), [])

    def test_an_unknown_disk_names_the_enrolled_ones(self):
        out, _ = self.remove("sda2", "sda2")
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("enrolled: old-part, new-part", str(out.code))

    def test_a_dry_run_says_what_would_go_and_asks_nothing(self):
        before = self.config_text()
        out, runner = self.remove("old-part", None, dry_run=True)
        self.assertEqual(out.code, 0, out)
        self.assertIn("the key file %s" % target.key_path(LUKS), out.out)
        self.assertEqual((self.config_text(), out.err), (before, ""))


ADOPT_TREE = lsblk_out(node(DEVICE, size=int(74.5 * GIB), fstype="crypto_LUKS", label="atom-restore-backup", uuid=LUKS.upper()))
LUKS_DUMP = "LUKS header information\nKeyslots:\n  0: luks2\n\tKey:        512 bits\n  1: luks2\n\tKey:        512 bits\nTokens:\n"


class AdoptRunner(FakeRunner):
    """The disk of an earlier installation: the passphrase opens slot 0; slot 1 holds the lost key until replaced,
    then the new key file opens it."""

    def __init__(self, world, tree=ADOPT_TREE, slot1=True, rules_=()):
        super().__init__(list(rules_) + rules(tree=(0, tree, "")) + [(["cryptsetup", "luksKillSlot"], 0, "", "")])
        self.world, self.slot1, self.added = world, slot1, None

    def _spawn(self, argv, *, input, text, timeout):
        if argv[:3] == ["cryptsetup", "open", "--test-passphrase"]:
            slot, by_key = argv[4], argv[5] == "--key-file" and argv[6] != "-"
            ok = (slot == "0" and not by_key and input == PASSPHRASE) or (slot == "1" and by_key and argv[6] == self.added)
            return (0 if ok else 2), "", "" if ok else "No key available with this passphrase."
        if argv[:2] == ["cryptsetup", "luksDump"]:
            return 0, LUKS_DUMP if self.slot1 else LUKS_DUMP.replace("  1: luks2\n\tKey:        512 bits\n", ""), ""
        if argv[:2] == ["cryptsetup", "luksAddKey"]:
            self.added = argv[-1]
        return super()._spawn(argv, input=input, text=text, timeout=timeout)


class AdoptTests(World):
    """5.2 `disk adopt` (step C4): an earlier installation's disk becomes this machine's; slot 1 is replaced."""

    def setUp(self):
        super().setUp()
        self.put(disk.ADOPT_MOUNT + "/" + target.MARKER, json.dumps({"format": 1, "tool": "atom-restore", "luks_uuid": LUKS,
                                                                   "target_id": LUKS, "btrfs_uuid": BTRFS, "name": "toshiba"}))
        self.mkdir(disk.ADOPT_MOUNT + "/bazzite_home/home.20261120T1200")
        self.mkdir(disk.ADOPT_MOUNT + "/bazzite_var/var.20261120T1200")
        self.runner = AdoptRunner(self)

    def restored_config(self):
        """config.json as B6 brought it back: the disk's entry is there, its key file is not."""
        with open(self.config_path, "w") as fh:
            fh.write(helpers.config_json(user="pedro", target=[{"luks_uuid": LUKS, "btrfs_uuid": BTRFS, "name": "toshiba"}]))

    def adopt(self, typed="y", runner=None):
        runner = runner or self.runner
        args = cli.build_parser().parse_args(["disk", "adopt", DEVICE, "--passphrase-file", self.passphrase_file()])
        out = helpers.call(disk.cmd_disk_adopt, self.ctx(config.load_config(self.config_path), runner), args,
                           stdin=FakeStdin(typed is not None, (typed or "") + "\n"))
        return out, runner

    def test_the_lost_key_is_replaced_in_slot_1(self):
        self.restored_config()
        out, runner = self.adopt()
        self.assertEqual(out.code, 0, out)
        key = target.key_path(LUKS)
        self.assertEqual(runner.mutating_calls(), [
            ["cryptsetup", "open", "--readonly", "--key-file=-", DEVICE, "atom-restore-adopt"],
            ["mount", "-o", "ro,compress=zstd:3,noatime", "/dev/mapper/atom-restore-adopt", disk.ADOPT_MOUNT],
            ["umount", disk.ADOPT_MOUNT],
            ["cryptsetup", "close", "atom-restore-adopt"],
            ["cryptsetup", "luksKillSlot", "--batch-mode", "--key-file=-", DEVICE, "1"],
            ["cryptsetup", "luksAddKey", "--key-slot", "1", "--key-file=-", DEVICE, key],
            ["udevadm", "control", "--reload"]])
        self.assertEqual(stat.S_IMODE(os.stat(self.path(key)).st_mode), 0o400)
        with open(self.path(key), "rb") as fh:
            self.assertEqual(len(fh.read()), 64)
        self.assertNotIn(PASSPHRASE, " ".join(" ".join(c) for c, _ in runner.calls))  # only on stdin
        self.assertIn(LUKS, self.read(render.UDEV_RULE_PATH))
        self.assertEqual([t.name for t in config.load_config(self.config_path).targets], ["toshiba"])  # not added twice
        self.assertIn("the disk toshiba: 2 snapshot(s), the newest var.20261120T1200", out.out)

    def test_without_its_target_one_is_added_from_the_marker(self):
        out, _ = self.adopt()
        self.assertEqual(out.code, 0, out)
        t = config.load_config(self.config_path).targets
        self.assertEqual([(x.luks_uuid, x.btrfs_uuid, x.name) for x in t], [(LUKS, BTRFS, "toshiba")])

    def test_an_empty_slot_1_is_not_killed(self):
        out, runner = self.adopt(runner=AdoptRunner(self, slot1=False))
        self.assertEqual(out.code, 0, out)
        self.assertNotIn("luksKillSlot", [c[1] for c in runner.mutating_calls()])

    def test_a_wrong_passphrase_changes_nothing(self):
        args = cli.build_parser().parse_args(["disk", "adopt", DEVICE, "--passphrase-file", self.passphrase_file("wrong")])
        out = helpers.call(disk.cmd_disk_adopt, self.ctx(config.load_config(self.config_path), self.runner), args)
        self.assertIsInstance(out.code, errors.Failure)
        self.assertIn("does not open slot 0", str(out.code))
        self.assertEqual(self.runner.mutating_calls(), [])

    def test_no_an_empty_answer_or_no_terminal_leaves_the_header_alone(self):
        for typed in ("n", "", "toshiba", None):
            self.setUp()
            out, runner = self.adopt(typed=typed)
            self.assertIsInstance(out.code, errors.Declined, typed)
            self.assertFalse(self.exists(target.key_path(LUKS)))
            self.assertEqual([c[1] for c in runner.mutating_calls() if c[0] == "cryptsetup"], ["open", "close"])

    def test_what_the_old_system_loses_is_said_before_the_question(self):
        out, _ = self.adopt(typed="n")
        self.assertIn("A system that still has the old key file can no longer open the disk with it.", out.out)
        self.assertIn("Replace the key of toshiba? [y/n]", out.err)

    def test_a_marker_of_another_disk_stops_after_closing(self):
        self.put(disk.ADOPT_MOUNT + "/" + target.MARKER, json.dumps({"format": 1, "tool": "atom-restore", "target_id": "other",
                                                                   "btrfs_uuid": BTRFS, "name": "x"}))
        out, runner = self.adopt()
        self.assertIsInstance(out.code, errors.Failure)
        self.assertIn("names another disk", str(out.code))
        self.assertEqual(runner.mutating_calls()[-1], ["cryptsetup", "close", "atom-restore-adopt"])

    def test_a_marker_of_an_unknown_format_stops_before_the_header_is_changed(self):
        # architecture review 2026-11-23: adopt checked only `tool`, `send` also the format; now both parse_marker
        self.put(disk.ADOPT_MOUNT + "/" + target.MARKER, json.dumps({"format": 2, "tool": "atom-restore", "target_id": LUKS,
                                                                   "btrfs_uuid": BTRFS, "name": "toshiba"}))
        out, runner = self.adopt()
        self.assertIsInstance(out.code, errors.Failure)
        self.assertIn("has format 2", str(out.code))
        self.assertFalse([c for c in runner.mutating_calls() if c[:2] in (["cryptsetup", "luksKillSlot"],
                                                                         ["cryptsetup", "luksAddKey"])])

    def test_refusals_before_the_passphrase(self):
        self.restored_config()
        self.put(target.key_path(LUKS), "key")
        runner = AdoptRunner(self)
        runner.added = target.key_path(LUKS)  # this machine's key opens it already
        for r, message in ((runner, "already this machine's backup disk toshiba"),
                           (AdoptRunner(self, tree=GOOD_TREE), "not a atom-restore backup disk")):
            out, _ = self.adopt(runner=r)
            self.assertIsInstance(out.code, errors.PreconditionError)
            self.assertIn(message, str(out.code))
            self.assertEqual(r.mutating_calls(), [])


class AdoptTimerOffTests(World):
    """ADR-0142: `disk adopt` ends with the warning when nothing sends by itself."""

    def setUp(self):
        World.setUp(self)
        self.put(disk.ADOPT_MOUNT + "/" + target.MARKER, json.dumps({"format": 1, "tool": "atom-restore", "luks_uuid": LUKS,
                                                                   "target_id": LUKS, "btrfs_uuid": BTRFS, "name": "toshiba"}))
        self.mkdir(disk.ADOPT_MOUNT + "/bazzite_home/home.20261120T1200")
        self.mkdir(disk.ADOPT_MOUNT + "/bazzite_var/var.20261120T1200")

    adopt = AdoptTests.adopt

    def test_the_timer_that_is_off_is_said_after_the_adoption(self):
        off = [(["systemctl", "is-enabled", render.SEND_TIMER], 1, "disabled\n", "")]
        out, _ = self.adopt(runner=AdoptRunner(self, rules_=off))
        self.assertEqual(out.code, 0, out)
        self.assertIn("atom-restore-send.timer is not enabled", out.err)
