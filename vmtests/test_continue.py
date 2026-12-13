"""The restore that continues by itself (spec 7.1, 7.2, E.21): started once with `--device` and `--reboot` on a fresh
system whose backup disk is closed, it opens the disk, reboots by itself after phase A and B9, and leaves an autostart
entry that runs its copy on the pool after the next login; the end of the restore removes both.

The login is not driven: the test runs the entry's command (without the terminal program) on a pseudo-terminal, as
the terminal would, with `--passphrase-file` added: answers typed ahead are lost to `getpass`, which flushes the
terminal's input when it turns the echo off (a person types after the prompt; the terminal path is a unit test).

    python3 tools/build.py && python3 -m unittest discover -s vmtests -p test_continue.py -v      (about 10 minutes)
"""
import shlex
import unittest

import scenario as sc
import vm

DISK = "continue-disk"
AUTOSTART = "/etc/xdg/autostart/atom-restore-restore.desktop"
COPY = sc.POOL + "/.atom-restore-restore/atom-restore"
PASS = ["--passphrase-file", "/root/backup-pass"]


class ContinueTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = sc.cached_source("small")  # lib/flatpak is kept: the image's Flatpaks are not needed (ADR-0090)
        vm.backup_overlay(DISK, cls.source.disk)

    @classmethod
    def tearDownClass(cls):
        vm.VM(name="continue-dst", backup=DISK).discard_backup()

    def entry_command(self, v):
        """The command of the autostart entry, without the terminal program and its flag."""
        text = sc.sh(v, "cat %s" % AUTOSTART).stdout
        exec_line = next(line for line in text.splitlines() if line.startswith("Exec="))
        argv = shlex.split(exec_line[len("Exec="):])
        self.assertEqual(argv[:2], ["xdg-terminal-exec", "--"])  # the image has the launcher of the default terminal
        return argv[2:]

    def closed(self, v):
        """The backup disk is neither open nor mounted."""
        self.assertNotIn("crypt", sc.sh(v, "lsblk -n -o TYPE /dev/vdb").stdout)

    def test_one_command_then_the_passphrase_and_the_plans(self):
        # what the checks below restore is in the source, so that none passes for want of it (ADR-0090)
        self.assertEqual(sc.missing(self.source, home=["Documents/after-savepoint.txt"], flatpaks=["org.example.Hello"]), [])
        t = sc.Timer()
        with vm.VM(name="continue-dst", backup=DISK) as v:
            sc.prepare_target(v)
            sc.sh(v, "umask 077 && printf %%s %s > /root/backup-pass" % shlex.quote(sc.PASSPHRASE))
            # the tool from the disk, as a person would take it: opened by hand once to copy it out, then closed
            sc.open_disk(v)
            # E.22: the source's send wrote the README of this disk, with the command that restores from it
            uuid = sc.sh(v, "cryptsetup luksUUID /dev/vdb").stdout.strip()
            readme = sc.sh(v, "cat %s/README.txt" % sc.MOUNT).stdout
            self.assertIn("restore system --device /dev/disk/by-uuid/%s --reboot" % uuid, readme)
            self.assertIn("a user named tester", readme)
            self.assertRegex(readme, r"the same image, ghcr\.io/ublue-os/bazzite[\w-]*: the restore refuses")  # M11
            sc.sh(v, "install -m 0755 %s/atom-restore/atom-restore /root/atom-restore && umount %s && cryptsetup close %s"
                  % (sc.MOUNT, sc.MOUNT, sc.MAPPER))
            self.closed(v)
            t.lap("prepare the target")

            before = v.boot_id()
            out = sc.on_terminal(v, ["/root/atom-restore", "restore", "system", "--device", "/dev/vdb",
                                     "--passphrase-file", "/root/backup-pass", "--reboot"], sc.A_ANSWERS).stdout  # pool, A0, A
            self.assertIn("A5  add kernel arguments: vmtest.test=1", out)
            self.assertNotIn("not tested on", out)  # a flagship has no warning (ADR-0038)
            self.assertIn("After the reboot and the login a terminal opens with: sudo %s restore system --device "
                          "/dev/disk/by-uuid/" % COPY, out)
            self.assertIn("Rebooting.", out)
            v.wait_boot(before)
            t.lap("phase A, the reboot by itself")

            command = self.entry_command(v)
            self.assertEqual(command[:5], ["sudo", COPY, "restore", "system", "--device"])
            self.assertTrue(command[5].startswith("/dev/disk/by-uuid/"), command)
            self.assertEqual(command[6:], ["--reboot", "--hold-terminal"])
            self.assertEqual(sc.sh(v, "stat -c %%a %s" % COPY).stdout.strip(), "700")
            self.closed(v)

            before = v.boot_id()
            # lib/flatpak is kept: C2 then installs from the list (ADR-0010)
            # home, the identity, /etc, var
            out = sc.on_terminal(v, command + PASS + ["--var-keep", "lib/flatpak"], sc.B_ANSWERS).stdout
            self.assertIn("B5  exchange", out)
            self.assertIn("Rebooting.", out)
            v.wait_boot(before)
            t.lap("phase B, the reboot by itself")
            self.closed(v)

            sc.local_flatpak(v)  # the remote of the backup's list, as Flathub is on a real system
            out = sc.on_terminal(v, self.entry_command(v) + PASS, [(sc.Q_FLATPAK, "y")]).stdout  # phase C: C1, C2
            self.assertTrue(out.rstrip().endswith("exit=0"), out)
            self.assertIn("Report (7.7, C5):", out)
            self.assertIn("sudo cryptsetup open /dev/vdb atom-restore-backup", out)  # C4 opens the disk the run closed
            t.lap("phase C")
            self.assertEqual(sc.sh(v, "ls %s %s 2>/dev/null; true" % (AUTOSTART, COPY)).stdout, "")  # both removed
            self.closed(v)  # the run closed the disk it opened
            self.assertIn("vmtest.test=1", sc.sh(v, "cat /proc/cmdline").stdout.split())
            got = sc.manifest(v, sc.HOME)
            self.assertEqual(sc.compare(self.source.final, got, skip=(".cache", "VMs")), [])
            t.done()


if __name__ == "__main__":
    unittest.main()
