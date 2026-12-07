"""T-full (spec 9.2, E.20): the whole data set, restored onto a new overlay of the base image as onto a replaced and
reinstalled system disk, from the savepoint (`--date`) and not from the newest backup, with `lib/flatpak` left out so
that C2 installs the system Flatpak from its remote (a repository in the VM: no network, E.15). Then the containers
start, and no unit fails besides those of the fresh system.

    python3 tools/build.py && python3 -m unittest discover -s vmtests -p test_full.py -v      (about 15 minutes)
"""
import unittest

import scenario as sc
import vm

DISK = "full-disk"
FRESH_FAILED = ["nvidia-cdi-refresh.path", "nvidia-cdi-refresh.service"]  # every boot of the fresh system (E.19)


class FullTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = sc.cached_source("small")  # lib/flatpak is kept: the image's Flatpaks are not needed (ADR-0090)
        vm.backup_overlay(DISK, cls.source.disk)

    @classmethod
    def tearDownClass(cls):
        vm.VM(name="full-dst", backup=DISK).discard_backup()

    def test_full(self):
        # what the checks below restore is in the source, so that none passes for want of it (ADR-0090)
        self.assertEqual(sc.missing(self.source, home=["Documents/after-savepoint.txt"],
                                    var=["lib/containers/storage", "usrlocal/bin/hello.sh"], flatpaks=["org.example.Hello"]), [])
        t = sc.Timer()
        with vm.VM(name="full-dst", backup=DISK) as v:
            sc.prepare_target(v)
            sc.open_disk(v)
            # the pool, the copy (A0), phase A, no reboot yet
            out = sc.restore(v, sc.A_ANSWERS + [(sc.Q_REBOOT, "n")], extra=["--date", self.source.savepoint_date]).stdout
            self.assertRegex(out, r"Backup: \S+ \S+ savepoint ")  # the savepoint, not the newest mirror
            self.assertIn("Reboot now, then run the same command again", out)
            t.lap("pool and phase A")

            v.reboot()
            sc.open_disk(v)
            # home, the identity (the same hardware: kept), /etc, var, no reboot yet
            out = sc.restore(v, sc.B_ANSWERS + [(sc.Q_REBOOT, "n")], extra=["--var-keep", "lib/flatpak"]).stdout.replace("\r", "")
            self.assertIn("kept by --var-keep: lib/flatpak", out)
            self.assertNotIn("the pairings of this computer's hardware", out)  # the same machine: the backup's
            self.assertIn("Reboot now, then run the same command again", out)
            t.lap("phase B")

            v.reboot()
            sc.local_flatpak(v)  # the remote of the backup's list, configured here as Flathub is on a real system
            sc.open_disk(v)
            out = sc.restore(v, [(sc.Q_PHASE_C, "y")]).stdout.replace("\r", "")  # phase C: C1, C2
            self.assertTrue(out.rstrip().endswith("exit=0"), out)
            self.assertIn("C2", out)
            t.lap("phase C")

            # the data of the savepoint, not of the later backup
            got = sc.manifest(v, sc.HOME)
            self.assertEqual(sc.compare(self.source.savepoint, got, skip=(".cache", "VMs")), [])
            self.assertNotIn("Documents/after-savepoint.txt", got)
            t.lap("manifest of home")

            # the system Flatpak that C2 installed, from the list of the backup
            apps = sc.sh(v, "flatpak list --system --app --columns=application").stdout.split()
            self.assertIn("org.example.Hello", apps)
            self.assertIn("org.kde.kcalc", apps)  # the fresh system's own
            t.lap("flatpak")

            # what C1 relabelled is as the policy says (before a container runs: its files get labels of their own)
            self.assertEqual(sc.sh(v, "restorecon -n -v -R /var/lib/containers /var/lib/bluetooth /var/usrlocal").stdout, "")

            # the containers: both exist and start (the rootful one came with var/lib/containers, the other with home)
            sc.sh(v, "podman start vmtest-root")
            self.assertEqual(sc.sh(v, "podman exec vmtest-root echo up").stdout.strip(), "up")
            sc.sh(v, "loginctl enable-linger tester; until [ -d /run/user/1000 ]; do sleep 1; done")
            user = "cd %s && runuser -u tester -- env XDG_RUNTIME_DIR=/run/user/1000 podman" % sc.HOME
            self.assertIn("vmtest-user", sc.sh(v, "%s ps -a --format '{{.Names}}'" % user).stdout)
            sc.sh(v, "%s start vmtest-user" % user)
            self.assertEqual(sc.sh(v, "%s exec vmtest-user echo up" % user).stdout.strip(), "up")
            t.lap("containers")

            self.assertEqual(sc.sh(v, "cat /var/lib/bluetooth/AA:BB:CC:DD:EE:FF/settings").stdout.strip(), "[General]")
            self.assertIn("vmtest.test=1", sc.sh(v, "cat /proc/cmdline").stdout.split())
            failed = sc.sh(v, "systemctl --failed --no-legend --plain").stdout
            self.assertEqual(sorted(line.split()[0] for line in failed.splitlines() if line.strip()), FRESH_FAILED)
            t.lap("the remaining checks")
            t.done()


if __name__ == "__main__":
    unittest.main()
