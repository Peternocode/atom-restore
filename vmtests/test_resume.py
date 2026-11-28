"""T-resume (spec 9.2, E.21): `restore system` is killed with SIGKILL inside the B7 copy, after the copy of one
directory and before the step is recorded; the rerun finishes and does not repeat the steps that were done.

    python3 tools/build.py && python3 -m unittest discover -s vmtests -p test_resume.py -v      (about 10 minutes)
"""
import json
import shlex
import time
import unittest

import scenario as sc
import vm

DISK = "resume-disk"


class ResumeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = sc.cached_source()  # built once, then reused (E.20)
        cls.source = source.final
        vm.backup_overlay(DISK, source.disk)

    @classmethod
    def tearDownClass(cls):
        vm.VM(name="resume-dst", backup=DISK).discard_backup()

    def state(self, v):
        return json.loads(sc.sh(v, "cat %s/.smartsnap-restore/state.json" % sc.POOL).stdout)

    def test_kill_in_the_copy_of_b7(self):
        with vm.VM(name="resume-dst", backup=DISK) as v:
            sc.prepare_target(v)
            sc.open_disk(v)
            out = sc.restore(v, ["y", "y", "n"]).stdout  # the pool, phase A, no reboot yet
            self.assertIn("Reboot now, then run the same command again", out)
            v.reboot()
            sc.open_disk(v)

            # the image's updater stages a new deployment after a while, and phase A would ask for another reboot
            sc.sh(v, "systemctl disable --now uupd.timer bootc-fetch-apply-updates.timer 2>/dev/null; true")

            # The kill is not raced against the copy (2026-11-26: polling missed it). A `cp` first in PATH runs the
            # real copy of this test's directory, then kills `restore system` (its parent) with SIGKILL before the step
            # is recorded: a crash at the same point on every run, after the change and before its record (the other
            # points, before and after every change, are tried on the doubles: tests/prop/test_restore_rerun.py).
            shim = ('#!/bin/sh\ncase "$*" in *lib/smartsnap-resume*)\n'
                    '  /usr/bin/cp "$@"; kill -KILL "$PPID"; touch /root/killed; exit 137;;\nesac\nexec /usr/bin/cp "$@"\n')
            sc.sh(v, "rm -f /root/killed && mkdir -p /root/shim && printf %%s %s > /root/shim/cp && chmod 0755 /root/shim/cp"
                  % shlex.quote(shim))
            # phase B in the background on a terminal. The outer shell's output is redirected too: otherwise ssh waits
            # for it and the command returns only when the restore has ended (found by three runs that never saw the cp)
            command = " ".join(shlex.quote(c) for c in
                               ["%s/smartsnap/smartsnap" % sc.MOUNT, "restore", "system", "--backup-root", sc.MOUNT,
                                # a directory of its own is copied and killed, not lib/flatpak (ADR-0010)
                                "--var-keep", "lib/flatpak", "--var-take", "lib/smartsnap-resume"])
            sc.sh(v, "printf 'y\\ny\\ny\\ny\\n' > /root/answers && setsid -f sh -c %s </dev/null >/dev/null 2>&1"
                  % shlex.quote("PATH=/root/shim:$PATH python3 -I -c %s %s < /root/answers > /root/first.log 2>&1"
                                % (shlex.quote(sc.PTY), command)))
            deadline = time.time() + 600
            while sc.sh(v, "test -e /root/killed", check=False).returncode != 0:
                self.assertLess(time.time(), deadline, sc.sh(v, "tail -n 20 /root/first.log").stdout)
                time.sleep(1)
            sc.sh(v, "sleep 2; rm -rf /root/shim")  # the terminal of the first run ends with its child
            self.assertEqual(sc.sh(v, "grep -l -e '[r]estore.system' /proc/[0-9]*/cmdline 2>/dev/null | wc -l").stdout.strip(), "0")

            killed = self.state(v)["steps"]
            for step in ("B1", "B2", "B4", "B5", "B6"):
                self.assertIn(step, killed, step)
            self.assertNotIn("B7.copy", killed)
            self.assertNotIn("B7", killed)
            subvols = sc.sh(v, "btrfs subvolume list %s" % sc.POOL).stdout
            self.assertRegex(subvols, r"path var\.restored\n")  # the half-made copy is there
            before = {s: killed[s]["done"] for s in killed}
            home_snapshots = sc.sh(v, "ls %s/_btrbk_snap" % sc.POOL).stdout

            out = sc.restore(v, ["y", "n"]).stdout.replace("\r", "")  # Apply? (the kept answers of B7), no reboot yet
            self.assertTrue(out.rstrip().endswith("exit=0"), out)
            for step in ("B1", "B2", "B4", "B5", "B6"):  # none of the finished steps is planned again
                self.assertNotRegex(out, r"\n\s+%s\s" % step)
            self.assertIn("Phase B, var:", out)  # only what is left is planned
            self.assertNotIn("Phase B, the data:", out)
            self.assertNotIn("Phase B, /etc:", out)
            self.assertIn("Reboot now, then run the same command again", out)  # B9

            done = self.state(v)["steps"]
            for step, when in before.items():
                self.assertEqual(done[step]["done"], when, step)  # records untouched
            self.assertIn("B7.copy", done)
            self.assertIn("B7", done)
            subvols = sc.sh(v, "btrfs subvolume list %s" % sc.POOL).stdout
            self.assertNotIn("interrupted", subvols)
            self.assertEqual(subvols.count("before-restore"), 2)  # one home, one var: nothing exchanged twice
            self.assertEqual(sc.sh(v, "ls %s/_btrbk_snap" % sc.POOL).stdout, home_snapshots)  # B1 did not receive again

            v.reboot()
            sc.local_flatpak(v)  # C2 installs the backup's list, lib/flatpak was kept
            sc.open_disk(v)
            out = sc.restore(v, ["y", "y", "y"]).stdout  # phase C: C1, C2
            self.assertTrue(out.rstrip().endswith("exit=0"), out)
            self.assertEqual(sc.compare(self.source, sc.manifest(v, sc.HOME), skip=(".cache", "VMs")), [])
            self.assertEqual(sc.sh(v, "/var/usrlocal/bin/hello.sh").stdout.strip(), "hello from the backup")
            self.assertEqual(sc.sh(v, "restorecon -n -v -R /var/usrlocal /var/lib/smartsnap-resume").stdout, "")
            self.assertEqual(sc.sh(v, "ls /var/lib/smartsnap-resume | wc -l").stdout.strip(), "4000")


if __name__ == "__main__":
    unittest.main()
