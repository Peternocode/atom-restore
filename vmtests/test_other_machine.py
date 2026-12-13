"""T-other-machine (spec 9.2, E.20): the same backup restored onto a machine with other DMI values (SMBIOS type 1).
The directories that belong to the hardware are not offered and do not come: the Bluetooth adapters' state, the
fingerprint readers', Thunderbolt's. The rest of `var` is offered as on the same machine.

    python3 tools/build.py && python3 -m unittest discover -s vmtests -p test_other_machine.py -v      (about 8 minutes)
"""
import unittest

import scenario as sc
import vm

DISK = "other-disk"
OTHER = {"manufacturer": "OtherMaker", "product": "Other Model 1", "serial": "OTHER-0001",
         "uuid": "7e4b1c52-0d3a-4f6b-9a1e-5c2d8f3b6a10"}


class OtherMachineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = sc.cached_source("small")  # lib/flatpak is kept: the image's Flatpaks are not needed (ADR-0090)
        vm.backup_overlay(DISK, cls.source.disk)

    @classmethod
    def tearDownClass(cls):
        vm.VM(name="other-dst", backup=DISK, smbios=OTHER).discard_backup()

    def test_hardware_directories_are_not_offered(self):
        # what the checks below restore is in the source, so that none passes for want of it (ADR-0090)
        self.assertEqual(sc.missing(self.source, var=["lib/bluetooth/AA:BB:CC:DD:EE:FF/settings", "usrlocal/bin/hello.sh"],
                                    flatpaks=["org.example.Hello"]), [])
        with vm.VM(name="other-dst", backup=DISK, smbios=OTHER) as v:
            self.assertIn("OtherMaker", sc.sh(v, "cat /sys/class/dmi/id/sys_vendor").stdout)
            sc.prepare_target(v, adapter=False)  # another machine has no adapter of the source's address
            sc.open_disk(v)
            out = sc.restore(v, sc.A_ANSWERS_COPY, extra=["--no-reboot"]).stdout  # the pool, the copy (A0), phase A, no reboot yet
            self.assertIn("Reboot now, then run the same command again", out)
            v.reboot()
            sc.open_disk(v)
            # lib/flatpak is kept: only test_restore copies it for real (ADR-0010)
            # home, the identity (another machine: new by default, ADR-0061), /etc, var
            out = sc.restore(v, sc.B_ANSWERS, extra=["--no-reboot", "--var-keep", "lib/flatpak"]).stdout.replace("\r", "")
            etc_plan = out.split("Phase B, /etc")[1].split("Phase B, var")[0]
            self.assertNotIn("hostname", etc_plan)  # the scenario copy: the identity stays (ADR-0132)
            self.assertRegex(out, r"the pairings of this computer's hardware: lib/bluetooth")  # this system's
            self.assertIn("kept by --var-keep: lib/flatpak", out)
            self.assertIn("Reboot now, then run the same command again", out)

            v.reboot()
            sc.local_flatpak(v)  # C2 installs the backup's list, lib/flatpak was kept
            sc.open_disk(v)
            out = sc.restore(v, [(sc.Q_FLATPAK, "y")]).stdout  # phase C: C1, C2
            self.assertTrue(out.rstrip().endswith("exit=0"), out)
            # nothing of the source's adapter came (bluez's own `mesh` is in the fresh system)
            self.assertNotIn("AA:BB:CC:DD:EE:FF", sc.sh(v, "ls /var/lib/bluetooth").stdout)
            self.assertEqual(sc.sh(v, "/var/usrlocal/bin/hello.sh").stdout.strip(), "hello from the backup")
            got = sc.manifest(v, sc.HOME)
            self.assertEqual(sc.compare(self.source.final, got, skip=(".cache", "VMs")), [])


if __name__ == "__main__":
    unittest.main()
