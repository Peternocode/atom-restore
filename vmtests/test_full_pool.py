"""A pool that cannot hold the backup's home (ADR-0129): after phase A the pool is filled until a few hundred MiB are
free, and phase B stops at its plan, before the question, with the numbers and with nothing changed (no
`home.restored`, no receive); the filler is removed, the same command is run again and goes on to the exchange and the
reboot. It shows on a real btrfs what the doubles take from the test: the `du -sb` of the backup's home, the free space
that `statvfs` gives, and the text of the refusal.

    python3 tools/build.py && python3 -m unittest discover -s vmtests -p test_full_pool.py -v      (about 9 minutes)
"""
import shlex
import unittest

import scenario as sc
import vm

DISK = "fullpool-disk"
AUTOSTART = "/etc/xdg/autostart/atom-restore-restore.desktop"
PASS = ["--passphrase-file", "/root/backup-pass"]
FILLER = sc.POOL + "/filler"


class FullPoolTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = sc.cached_source("small")
        vm.backup_overlay(DISK, cls.source.disk)

    @classmethod
    def tearDownClass(cls):
        vm.VM(name="fullpool-dst", backup=DISK).discard_backup()

    def entry_command(self, v):
        text = sc.sh(v, "cat %s" % AUTOSTART).stdout
        exec_line = next(line for line in text.splitlines() if line.startswith("Exec="))
        return shlex.split(exec_line[len("Exec="):])[2:]

    def test_phase_b_refuses_a_pool_without_room_and_goes_on_when_there_is(self):
        t = sc.Timer()
        with vm.VM(name="fullpool-dst", backup=DISK) as v:
            sc.prepare_target(v)
            sc.sh(v, "umask 077 && printf %%s %s > /root/backup-pass" % shlex.quote(sc.PASSPHRASE))
            sc.open_disk(v)
            sc.sh(v, "install -m 0755 %s/atom-restore/atom-restore /root/atom-restore && umount %s && cryptsetup close %s"
                  % (sc.MOUNT, sc.MOUNT, sc.MAPPER))
            before = v.boot_id()
            sc.on_terminal(v, ["/root/atom-restore", "restore", "system", "--device", "/dev/vdb"] + PASS + ["--reboot"],
                           sc.A_ANSWERS)
            v.wait_boot(before)
            t.lap("phase A, the reboot by itself")

            free = int(sc.sh(v, "df -B1 --output=avail %s | tail -1" % sc.POOL).stdout.strip())
            sc.sh(v, "fallocate -l %d %s && sync" % (free - (300 << 20), FILLER))
            out = sc.on_terminal(v, self.entry_command(v) + PASS + ["--var-keep", "lib/flatpak"],
                               [("Press Enter to close this window.", "")]).stdout  # the terminal is held (E.21)
            self.assertRegex(out, r"the home of the backup needs [\d.]+ \w+B and the pool has [\d.]+ \w+B free")
            self.assertIn("nothing was changed", out)
            self.assertTrue(out.rstrip().endswith("exit=3"), out)
            self.assertEqual(sc.sh(v, "ls %s | grep -c 'home.restored'; true" % sc.POOL).stdout.strip(), "0")
            t.lap("the refusal")

            sc.sh(v, "rm %s && sync" % FILLER)
            before = v.boot_id()
            out = sc.on_terminal(v, self.entry_command(v) + PASS + ["--var-keep", "lib/flatpak"], sc.B_ANSWERS).stdout
            self.assertIn("B5  exchange", out)
            v.wait_boot(before)
            t.lap("phase B, with room")
            t.done()


if __name__ == "__main__":
    unittest.main()
