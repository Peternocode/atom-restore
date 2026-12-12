"""A restore that is stopped after phase A, the way back, and `restore system --abandon` (ADR-0106, ADR-0108, ADR-0119,
E.21): the person restores as far as the first reboot, takes the pinned copy in the boot menu (the lines the program
printed, followed), and does not want to go on. The continuation is still in the autostart of the system that
started (ADR-0118: the copy of A0 inherits the entry), and the command takes it away, without the backup disk and
without a passphrase, and keeps the record.

    python3 tools/build.py && python3 -m unittest discover -s vmtests -p test_abandon.py -v      (about 6 minutes)
"""
import json
import shlex
import unittest

import scenario as sc
import vm

DISK = "abandon-disk"
AUTOSTART = "/etc/xdg/autostart/atom-restore-restore.desktop"
RESTORE = sc.POOL + "/.atom-restore-restore"
COPY = RESTORE + "/atom-restore"


class AbandonTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = sc.cached_source("small")
        vm.backup_overlay(DISK, cls.source.disk)

    @classmethod
    def tearDownClass(cls):
        vm.VM(name="abandon-dst", backup=DISK).discard_backup()

    def test_the_way_back_after_phase_a_then_abandon(self):
        t = sc.Timer()
        with vm.VM(name="abandon-dst", backup=DISK) as v:
            sc.prepare_target(v)
            sc.sh(v, "umask 077 && printf %%s %s > /root/backup-pass" % shlex.quote(sc.PASSPHRASE))
            sc.open_disk(v)
            sc.sh(v, "install -m 0755 %s/atom-restore/atom-restore /root/atom-restore && umount %s && cryptsetup close %s"
                  % (sc.MOUNT, sc.MOUNT, sc.MAPPER))
            before = v.boot_id()
            out = sc.on_terminal(v, ["/root/atom-restore", "restore", "system", "--device", "/dev/vdb",
                                     "--passphrase-file", "/root/backup-pass", "--reboot"], sc.A_ANSWERS).stdout
            commands, entry = sc.way_back(out)
            self.assertIsNotNone(entry, out)
            v.wait_boot(before)
            self.assertIn("vmtest.test=1", sc.sh(v, "cat /proc/cmdline").stdout.split())  # the new deployment (A5)
            t.lap("phase A, the reboot by itself")

            # the way back, as printed: the pinned copy in the boot menu, made the default, then the restart
            v.reboot_to_entry(entry)
            booted = [d for d in json.loads(sc.sh(v, "rpm-ostree status --json").stdout)["deployments"] if d["booted"]]
            self.assertEqual([d["pinned"] for d in booted], [True])
            self.assertNotIn("vmtest.test=1", sc.sh(v, "cat /proc/cmdline").stdout.split())
            for command in commands:
                if command.startswith("ostree admin set-default ") and "<" not in command:  # the exchanges were not made yet
                    sc.sh(v, command)
            v.reboot()
            self.assertNotIn("vmtest.test=1", sc.sh(v, "cat /proc/cmdline").stdout.split())
            t.lap("the way back")

            # what a stopped restore leaves: the record and the copy of the tool in the pool
            self.assertEqual(sc.sh(v, "test -e %s/state.json && echo there" % RESTORE).stdout.strip(), "there")
            out = sc.on_terminal(v, [COPY, "restore", "system", "--abandon"], [("Abandon this restore?", "y")]).stdout
            self.assertTrue(out.rstrip().endswith("exit=0"), out)
            self.assertIn("Abandoned. The record is kept in", out)
            self.assertEqual(sc.sh(v, "ls %s %s 2>/dev/null; true" % (AUTOSTART, COPY)).stdout, "")  # both removed
            aside = sc.sh(v, "ls -d %s.abandoned-*" % RESTORE).stdout.split()
            self.assertEqual(len(aside), 1, aside)
            kept = sc.sh(v, "ls %s" % aside[0]).stdout.split()
            self.assertIn("state.json", kept)
            self.assertIn("run.log", kept)
            self.assertEqual(sc.sh(v, "ls -d %s 2>/dev/null; true" % RESTORE).stdout, "")  # a new restore starts clean
            self.assertEqual(sc.sh(v, "%s restore system --abandon" % "/root/atom-restore").stdout.strip(),
                             "There is no restore in progress; nothing to abandon.")
            t.lap("abandon")
            t.done()


if __name__ == "__main__":
    unittest.main()
