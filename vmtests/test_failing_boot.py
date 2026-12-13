"""The new default deployment does not boot, and the way back (ADR-0106, ADR-0108, ADR-0118; the row "failing boot"
of E.20): after phase A the machine stops in emergency mode, the person presses reset, takes the pinned copy in the
boot menu and follows the printed lines. What fails here is a mount of `/etc/fstab` that only the new deployment
gets: the person's `/etc` is merged into it at shutdown, after the copy of A0 was made.

    python3 tools/build.py && python3 -m unittest discover -s vmtests -p test_failing_boot.py -v
"""
import json
import unittest

import scenario as sc
import vm

DISK = "failing-boot-disk"
RESTORE = sc.POOL + "/.atom-restore-restore"
BROKEN = "/dev/disk/by-label/vmtest-absent /var/mnt/vmtest-absent ext4 x-systemd.device-timeout=10s 0 0"
STUCK_AFTER = 180  # longer than a boot of this machine takes to answer


class FailingBootTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = sc.cached_source("small")
        vm.backup_overlay(DISK, cls.source.disk)

    @classmethod
    def tearDownClass(cls):
        vm.VM(name="failing-boot-dst", backup=DISK).discard_backup()

    def test_a_new_deployment_that_does_not_boot_leaves_the_way_back(self):
        t = sc.Timer()
        with vm.VM(name="failing-boot-dst", backup=DISK) as v:
            sc.prepare_target(v)
            sc.take_tool(v)
            out = sc.on_terminal(v, ["/root/atom-restore", "restore", "system", "--device", "/dev/vdb",
                                     "--passphrase-file", "/root/backup-pass", "--no-reboot"], sc.A_ANSWERS).stdout
            commands, entry = sc.way_back(out)
            self.assertIsNotNone(entry, out)
            sc.sh(v, "echo '%s' >> /etc/fstab" % BROKEN)
            before = v.boot_id()
            v.ssh("systemctl reboot", check=False, timeout=30)
            with self.assertRaises(vm.HarnessError):  # the new deployment never answers
                v.wait_boot(before, STUCK_AFTER)
            v.screenshot()
            t.lap("phase A, the new deployment that does not boot")

            v.reboot_to_entry(entry, stuck=before)
            booted = [d for d in json.loads(sc.sh(v, "rpm-ostree status --json").stdout)["deployments"] if d["booted"]]
            self.assertEqual([d["pinned"] for d in booted], [True])
            self.assertEqual(sc.sh(v, "grep -c vmtest-absent /etc/fstab; true").stdout.strip(), "0")
            for command in commands:
                if command.startswith("ostree admin set-default ") and "<" not in command:  # the exchanges were not made yet
                    sc.sh(v, command)
            v.reboot()  # by itself: the copy is the default now
            self.assertNotIn("vmtest.test=1", sc.sh(v, "cat /proc/cmdline").stdout.split())
            self.assertEqual(sc.sh(v, "test -e %s/state.json && echo there" % RESTORE).stdout.strip(), "there")
            t.lap("the way back")
            t.done()


if __name__ == "__main__":
    unittest.main()
