"""restore_disk.py: `restore system --device` opens the backup disk read-only for the run and closes it again; the
LUKS UUID of a disk opened by hand (spec 7.1, E.21)."""
import types
from unittest import mock

import helpers
from helpers import lsblk_out, node

from smartsnap import errors, restore_disk

DEVICE = "/dev/vdz2"
LUKS = "dc7b0513-914e-43a1-8fdc-afabbdac2189"
PASSPHRASE = "a passphrase of the disk"
OPEN = ["cryptsetup", "open", "--readonly", "--key-file=-", DEVICE, "atom-restore-restore"]
MOUNT = ["mount", "-o", "ro,compress=zstd:3,noatime", "/dev/mapper/atom-restore-restore", restore_disk.MOUNT]


def closed():
    return lsblk_out(node(DEVICE, fstype="crypto_LUKS", label="atom-restore-backup", uuid=LUKS.upper()))


def opened_by(mapper, mounts=()):
    return lsblk_out(node(DEVICE, fstype="crypto_LUKS", label="atom-restore-backup", uuid=LUKS, children=[
        node(mapper, type_="crypt", fstype="btrfs", label="atom-restore-backup", mounts=mounts)]))


class OpenedTests(helpers.World):
    def setUp(self):
        super().setUp()
        self.secret = self.put("/root/pass", PASSPHRASE + "\n", mode=0o600)

    def use(self, rules, dry_run=False, inside=None):
        """Run the block of `opened` with `rules`; returns (Outcome, runner) with the mount point as the code."""
        runner = helpers.FakeRunner(rules, dry_run=dry_run)
        ctx = self.make_ctx(runner)

        def body():
            with restore_disk.opened(ctx, DEVICE, self.secret) as where:
                if inside:
                    inside()
                return where
        return helpers.call(body), runner

    def commands(self, runner):
        return [argv for argv, _ in runner.calls if argv[0] != "lsblk"]

    def test_a_closed_disk_is_opened_read_only_with_the_passphrase_and_closed_after(self):
        out, runner = self.use([(["lsblk"], 0, closed(), ""), (["cryptsetup"], 0, "", ""), (["mount"], 0, "", ""),
                                (["umount"], 0, "", "")])
        self.assertEqual(out.code, restore_disk.MOUNT, out)
        self.assertEqual(self.commands(runner), [OPEN, MOUNT, ["umount", restore_disk.MOUNT],
                                                 ["cryptsetup", "close", "atom-restore-restore"]])
        self.assertEqual(runner.inputs[1], PASSPHRASE)  # on stdin only
        self.assertNotIn(PASSPHRASE, " ".join(" ".join(argv) for argv, _ in runner.calls))

    def test_a_disk_the_file_manager_opened_and_mounted_is_used_as_it_is(self):
        where = "/run/media/tester/atom-restore-backup"
        out, runner = self.use([(["lsblk"], 0, opened_by("/dev/mapper/luks-" + LUKS, [where]), "")])
        self.assertEqual(out.code, where, out)
        self.assertEqual(self.commands(runner), [])

    def test_a_disk_open_but_not_mounted_is_mounted_and_left_open(self):
        mapper = "/dev/mapper/luks-" + LUKS
        out, runner = self.use([(["lsblk"], 0, opened_by(mapper), ""), (["mount"], 0, "", ""), (["umount"], 0, "", "")])
        self.assertEqual(out.code, restore_disk.MOUNT, out)
        self.assertEqual(self.commands(runner), [["mount", "-o", "ro,compress=zstd:3,noatime", mapper, restore_disk.MOUNT],
                                                 ["umount", restore_disk.MOUNT]])

    def test_another_device_is_refused_before_the_passphrase(self):
        other = lsblk_out(node(DEVICE, fstype="crypto_LUKS", label="something-else", uuid=LUKS))
        out, runner = self.use([(["lsblk"], 0, other, "")])
        self.assertIsInstance(out.code, errors.PreconditionError)
        self.assertIn("not a atom-restore backup disk", str(out.code))
        self.assertEqual(self.commands(runner), [])

    def test_a_wrong_passphrase_stops_with_nothing_left_open(self):
        out, runner = self.use([(["lsblk"], 0, closed(), ""), (["cryptsetup", "open"], 2, "", "No key available")])
        self.assertIsInstance(out.code, errors.Failure)
        self.assertIn("No key available", str(out.code))
        self.assertEqual(self.commands(runner), [OPEN])

    def typed(self, codes):
        """Run `opened` with a typed passphrase and these exit codes of cryptsetup, in order (ADR-0119)."""
        asked = []
        runner = helpers.FakeRunner([(["lsblk"], 0, closed(), ""), (["cryptsetup", "close"], 0, "", ""),
                                     (["mount"], 0, "", ""), (["umount"], 0, "", "")])
        answers = iter(codes)
        run = runner.run

        def fake(argv, *args, **kwargs):
            if argv[:2] != ["cryptsetup", "open"]:
                return run(argv, *args, **kwargs)
            code = next(answers)
            return types.SimpleNamespace(returncode=code, stdout="", stderr="No key available" if code else "")
        runner.run = fake

        def body():
            with restore_disk.opened(self.make_ctx(runner), DEVICE, None) as where:
                return where
        with mock.patch.object(restore_disk, "read_passphrase", lambda args, new: asked.append(1) or PASSPHRASE):
            return helpers.call(body), len(asked)

    def test_a_wrong_typed_passphrase_is_asked_for_again(self):
        out, asked = self.typed([2, 0])
        self.assertEqual((out.code, asked), (restore_disk.MOUNT, 2), out)
        self.assertIn("try again (2 of 3)", out.err)

    def test_three_wrong_passphrases_stop_and_another_failure_stops_at_once(self):
        out, asked = self.typed([2, 2, 2])
        self.assertIsInstance(out.code, errors.WrongPassphrase)
        self.assertEqual(asked, 3)
        out, asked = self.typed([1])
        self.assertIsInstance(out.code, errors.Failure)
        self.assertEqual(asked, 1)

    def test_an_error_inside_still_unmounts_and_closes(self):
        def fail():
            raise errors.VerificationError("a step failed")
        out, runner = self.use([(["lsblk"], 0, closed(), ""), (["cryptsetup"], 0, "", ""), (["mount"], 0, "", ""),
                                (["umount"], 0, "", "")], inside=fail)
        self.assertIsInstance(out.code, errors.VerificationError)
        self.assertEqual(self.commands(runner)[-2:], [["umount", restore_disk.MOUNT],
                                                     ["cryptsetup", "close", "atom-restore-restore"]])

    def test_a_dry_run_opens_the_disk_too_because_the_plans_read_it(self):
        out, runner = self.use([(["lsblk"], 0, closed(), ""), (["cryptsetup"], 0, "", ""), (["mount"], 0, "", ""),
                                (["umount"], 0, "", "")], dry_run=True)
        self.assertEqual(out.code, restore_disk.MOUNT, out)
        self.assertEqual(runner.mutating_calls(), [])  # opening changes neither system nor disk
        self.assertEqual(self.commands(runner)[:2], [OPEN, MOUNT])


class LuksUuidTests(helpers.World):
    def uuid(self, rules):
        return restore_disk.luks_uuid(self.make_ctx(helpers.FakeRunner(rules)), "/run/media/backup")

    def test_the_luks_container_under_the_mount(self):
        mapper = "/dev/mapper/luks-" + LUKS
        inverse = lsblk_out(node(mapper, type_="crypt", fstype="btrfs", children=[
            node(DEVICE, fstype="crypto_LUKS", label="atom-restore-backup", uuid=LUKS.upper())]))
        self.assertEqual(self.uuid([(["findmnt"], 0, mapper + "\n", ""), (["lsblk"], 0, inverse, "")]), LUKS)

    def test_none_for_a_backup_on_a_plain_disk_or_not_mounted(self):
        plain = lsblk_out(node("/dev/vdz1", fstype="btrfs"))
        self.assertIsNone(self.uuid([(["findmnt"], 0, "/dev/vdz1\n", ""), (["lsblk"], 0, plain, "")]))
        self.assertIsNone(self.uuid([(["findmnt"], 1, "", "")]))
