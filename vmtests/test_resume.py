"""T-resume (spec 9.2, E.21): `restore system` is killed with SIGKILL inside the B7 copy, after the copy of one row
of this system's `var` (`lib/systemd`, 7.5) and before the step is recorded; the rerun finishes and does not repeat
the steps that were done.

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
    maxDiff = None  # a difference of labels is read whole
    @classmethod
    def setUpClass(cls):
        source = sc.cached_source()  # built once, then reused (E.20); the full one: B7 receives all of lib/flatpak
        cls.whole = source
        cls.source = source.final
        vm.backup_overlay(DISK, source.disk)

    @classmethod
    def tearDownClass(cls):
        vm.VM(name="resume-dst", backup=DISK).discard_backup()

    def state(self, v):
        return json.loads(sc.sh(v, "cat %s/.atom-restore-restore/state.json" % sc.POOL).stdout)

    def test_kill_in_the_copy_of_b7(self):
        # what the checks below restore is in the source, so that none passes for want of it (ADR-0090)
        self.assertEqual(sc.missing(self.whole, var=["lib/flatpak/repo", "lib/systemd", "lib/vmtest-ids/state",
                                                     "usrlocal/bin/hello.sh"]), [])
        with vm.VM(name="resume-dst", backup=DISK) as v:
            sc.prepare_target(v)
            sc.open_disk(v)
            out = sc.restore(v, sc.A_ANSWERS + [(sc.Q_REBOOT, "n")]).stdout  # the pool, the copy (A0), phase A, no reboot yet
            self.assertIn("Reboot now, then run the same command again", out)
            v.reboot()
            sc.open_disk(v)

            # the image's updater stages a new deployment after a while, and phase A would ask for another reboot
            sc.sh(v, "systemctl disable --now uupd.timer bootc-fetch-apply-updates.timer 2>/dev/null; true")

            # The kill is not raced against the copy (2026-11-26: polling missed it). A `cp` first in PATH runs the
            # real copy of this test's directory, then kills `restore system` (its parent) with SIGKILL before the step
            # is recorded: a crash at the same point on every run, after the change and before its record (the other
            # points, before and after every change, are tried on the doubles: tests/prop/test_restore_rerun.py).
            shim = ('#!/bin/sh\ncase "$*" in *var.restored/lib/systemd*)\n'
                    '  /usr/bin/cp "$@"; touch /root/killed; kill -KILL "$PPID"; exit 137;;\nesac\nexec /usr/bin/cp "$@"\n')
            # the mark comes before the kill: the run is the leader of its terminal's session (pty.spawn), and its death
            # hangs up the foreground group, this shim too, before a `touch` after the kill (2026-12-01: two runs)
            sc.sh(v, "rm -f /root/killed && mkdir -p /root/shim && printf %%s %s > /root/shim/cp && chmod 0755 /root/shim/cp"
                  % shlex.quote(shim))
            # phase B in the background on a terminal. The outer shell's output is redirected too: otherwise ssh waits
            # for it and the command returns only when the restore has ended (found by three runs that never saw the cp)
            command = " ".join(shlex.quote(c) for c in
                               ["%s/atom-restore/atom-restore" % sc.MOUNT, "restore", "system", "--backup-root", sc.MOUNT,
                                # the copy of a row of this system's (lib/systemd) is killed (7.5)
                                "--var-keep", "lib/flatpak"])
            sc.sh(v, "printf 'y\\ny\\ny\\ny\\n' > /root/answers && setsid -f sh -c %s </dev/null >/dev/null 2>&1"
                  % shlex.quote("PATH=/root/shim:$PATH python3 -I -c %s %s < /root/answers > /root/first.log 2>&1"
                                % (shlex.quote(sc.PTY), command)))
            # phase B up to the kill; since M13 it includes the receive of the backup's var whole (6.8 GiB), which
            # outgrew 600 s (2026-11-30: every question answered, still receiving)
            deadline = time.time() + 1800
            while sc.sh(v, "test -e /root/killed", check=False).returncode != 0:
                if time.time() >= deadline:  # what the run was doing when it timed out, with the questions asked
                    self.fail(sc.sh(v, "cat /root/first.log; ps -eo pid,ppid,etime,stat,wchan:24,args --forest").stdout)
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

            out = sc.restore(v, [(sc.Q_REBOOT, "n")]).stdout.replace("\r", "")  # B7 was confirmed before; no reboot yet
            self.assertTrue(out.rstrip().endswith("exit=0"), out)
            for step in ("B1", "B2", "B4", "B5", "B6"):  # none of the finished steps is planned again
                self.assertNotRegex(out, r"\n\s+%s\s" % step)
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
            out = sc.restore(v, [(sc.Q_PHASE_C, "y")]).stdout  # phase C: C1, C2
            self.assertTrue(out.rstrip().endswith("exit=0"), out)
            self.assertEqual(sc.compare(self.source, sc.manifest(v, sc.HOME), skip=(".cache", "VMs")), [])
            self.assertEqual(sc.sh(v, "/var/usrlocal/bin/hello.sh").stdout.strip(), "hello from the backup")
            # what C1 relabelled is as the policy says (E.21, C1); lib/flatpak is left out: C2 installed into it
            # after C1, and flatpak labels the objects it pulls itself (seen 2026-11-30: user_tmp_t on a .commit)
            self.assertEqual(sc.sh(v, "restorecon -n -v -R -x -e /var/lib/flatpak /var").stdout, "")
            self.assertEqual(sc.sh(v, "cat /var/lib/vmtest-ids/state").stdout, "state\n")  # the backup's var


if __name__ == "__main__":
    unittest.main()
