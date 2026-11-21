"""`restore system` end to end so far (spec E.20, E.21): phases A and B of a populated source VM, restored onto a
fresh overlay of the base image from the shared backup disk. Grows into T-full with /etc, var and phase C.

    python3 tools/build.py && python3 -m unittest discover -s vmtests -p test_restore.py -v      (about 9 minutes)
"""
import unittest

import scenario as sc
import vm

DISK = "restore-disk"
FRESH_FAILED = ["nvidia-cdi-refresh.path", "nvidia-cdi-refresh.service"]  # every boot of the fresh system (E.19)


class RestoreTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        vm.VM(name="restore-src", backup=DISK).discard_backup()
        with vm.VM(name="restore-src", backup=DISK) as src:
            sc.prepare_source(src)
            sc.populate(src)
            sc.enroll(src)
            cls.source = sc.manifest(src, sc.HOME)
            sc.sh(src, "%s send" % sc.TOOL)

    @classmethod
    def tearDownClass(cls):
        vm.VM(name="restore-dst", backup=DISK).discard_backup()

    def test_phases_a_and_b(self):
        with vm.VM(name="restore-dst", backup=DISK) as v:
            sc.open_disk(v)
            out = sc.restore(v, ["y", "y"]).stdout  # the pool, phase A
            self.assertIn("A5  add kernel arguments: smartsnap.test=1", out)
            self.assertIn("Reboot now, then run the same command again", out)
            self.assertTrue(out.rstrip().endswith("exit=0"), out)

            v.reboot()
            sc.open_disk(v)
            out = sc.restore(v, ["y"]).stdout  # phase B
            self.assertIn("B5  exchange", out)
            self.assertTrue(out.rstrip().endswith("exit=0"), out)

            v.reboot()  # B9, by hand until the restore asks for it
            self.assertIn("smartsnap.test=1", sc.sh(v, "cat /proc/cmdline").stdout.split())
            got = sc.manifest(v, sc.HOME)
            self.assertEqual(sc.compare(self.source, got, skip=(".cache", "VMs")), [])
            for sub in (".cache", "VMs"):
                self.assertTrue(got[sub]["subvolume"], sub)
                self.assertEqual(sorted(p for p in got if p.startswith(sub + "/")), [sub + "/NOT-BACKED-UP.txt"])
            self.assertEqual(sc.sh(v, "restorecon -n -v -R %s" % sc.HOME).stdout, "")  # every label as the policy says
            subvols = sc.sh(v, "btrfs subvolume list %s" % sc.POOL).stdout
            self.assertRegex(subvols, r"path home\.before-restore\.\d{8}T\d{6}\n")
            self.assertRegex(subvols, r"path _btrbk_snap/home\.\d{8}T\d{4}\n")  # the parent of the next send (3.4)
            failed = sc.sh(v, "systemctl --failed --no-legend --plain").stdout
            self.assertEqual(sorted(line.split()[0] for line in failed.splitlines() if line.strip()), FRESH_FAILED)


if __name__ == "__main__":
    unittest.main()
