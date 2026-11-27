"""tools/vm.py: what the VM disks take on the host (E.20). The rest of the harness is tested by running it (level 2)."""
import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

import helpers

sys.path.insert(0, os.path.join(helpers.ROOT, "tools"))
import vm  # noqa: E402


class VMDirCase(helpers.TestCase):
    """A VM directory of its own, empty."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        patch = mock.patch.dict(os.environ, {"SMARTSNAP_VM_DIR": self.dir})
        patch.start()
        self.addCleanup(patch.stop)

    def image(self, name, size):
        with open(os.path.join(self.dir, name), "wb") as fh:
            fh.write(b"x" * size)


class WritesTests(VMDirCase):
    def summary(self, since=""):
        out = io.StringIO()
        with redirect_stdout(out):
            vm.writes(since)
        return out.getvalue()

    def test_a_discarded_overlay_is_recorded_with_what_it_allocated(self):
        self.image("t.qcow2", 1 << 20)
        self.image("t-vars.qcow2", 4096)
        self.image("t-backup.qcow2", 2 << 20)
        vm.VM(name="t").discard()
        with open(os.path.join(self.dir, vm.WRITES_LOG)) as fh:
            lines = [line.split() for line in fh]
        self.assertEqual([(l[2], l[3]) for l in lines], [("t.qcow2", "overlay_of_t"), ("t-vars.qcow2", "overlay_of_t"),
                                                         ("t-backup.qcow2", "overlay_of_t")])
        self.assertGreaterEqual(int(lines[0][1]), 1 << 20)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "t.qcow2")))

    def test_a_shared_backup_disk_is_kept_by_discard_and_recorded_when_it_goes(self):
        self.image("shared.qcow2", 1 << 20)
        v = vm.VM(name="t", backup="shared")
        v.discard()
        self.assertTrue(os.path.exists(os.path.join(self.dir, "shared.qcow2")))
        v.discard_backup()
        with open(os.path.join(self.dir, vm.WRITES_LOG)) as fh:
            self.assertIn("backup_disk_of_t", fh.read())

    def test_the_summary_adds_up_per_day_and_from_a_time_on(self):
        with open(os.path.join(self.dir, vm.WRITES_LOG), "w") as fh:
            fh.write("2026-11-23T10:00:00 2000000000 a.qcow2 x\n2026-11-24T09:00:00 500000000 b.qcow2 x\n"
                     "2026-11-24T11:00:00 500000000 c.qcow2 x\n")
        self.assertIn("total           3.0 GB", self.summary())
        self.assertIn("2026-11-24      1.0 GB", self.summary())
        self.assertIn("total           0.5 GB since 2026-11-24T10", self.summary("2026-11-24T10"))


class AssetTests(VMDirCase):
    """What the tests take from outside (E.15, E.19): fetched once by `fetch`, never downloaded by a run."""

    def test_a_missing_asset_stops_the_run_with_what_to_run(self):
        with self.assertRaisesRegex(vm.HarnessError, r"no busybox\.tar in .*; run python3 tools/vm\.py fetch"):
            vm.asset(vm.BUSYBOX_ARCHIVE)

    def test_fetch_keeps_an_asset_that_is_there_and_downloads_nothing(self):
        self.image(vm.BUSYBOX_ARCHIVE, 10)
        with mock.patch.object(vm, "_run") as run, redirect_stdout(io.StringIO()):
            vm.fetch()
        run.assert_not_called()
        self.assertEqual(vm.asset(vm.BUSYBOX_ARCHIVE), os.path.join(self.dir, vm.BUSYBOX_ARCHIVE))

    def test_fetch_takes_the_pinned_image_under_the_name_the_data_script_uses(self):
        with mock.patch.object(vm, "_run") as run, mock.patch.object(vm.os, "rename") as rename, \
                redirect_stdout(io.StringIO()):
            vm.fetch()
        argv = run.call_args[0][0]
        self.assertEqual(argv[0], "skopeo")
        self.assertRegex(argv[-2], r"^docker://docker\.io/library/busybox@sha256:[0-9a-f]{64}$")
        self.assertTrue(argv[-1].endswith(".part:docker.io/library/busybox:latest"))
        rename.assert_called_once()

    def test_the_guest_network_reaches_nothing_beyond_the_host(self):
        self.image("id_ed25519", 1)
        self.image("id_ed25519.pub", 1)
        argv = vm.VM(name="t").channel_args()
        nic = argv[argv.index("-nic") + 1].split(",")
        self.assertIn("restrict=on", nic)
        self.assertTrue(any(o.startswith("hostfwd=tcp:127.0.0.1:") for o in nic))  # ssh still reaches the guest


class BaseTests(helpers.TestCase):
    def test_the_base_of_the_vm_tests_and_another_system_by_name(self):
        with mock.patch.dict(os.environ, {"SMARTSNAP_VM_BASE": ""}):
            self.assertEqual(vm.base_names(), ("base.qcow2", "base-vars.qcow2"))
        with mock.patch.dict(os.environ, {"SMARTSNAP_VM_BASE": "kinoite"}):
            self.assertEqual(vm.base_names(), ("kinoite.qcow2", "kinoite-vars.qcow2"))
        for bad in ("../x", "a b", "x/y"):
            with self.assertRaises(vm.HarnessError):
                vm.base_names(bad)


if __name__ == "__main__":
    unittest.main()


class HardwareTests(VMDirCase):
    """E.19: a base installed on other hardware boots on that hardware every time (M13 step 2)."""

    def test_without_a_profile_the_machine_is_the_default_one(self):
        self.assertEqual(vm.hardware("base.qcow2"), vm.DEFAULT_HARDWARE)
        argv = vm.qemu_argv("t.qcow2", "t-vars.qcow2", 2)
        self.assertIn("virtio-blk-pci,drive=system,serial=smartsnap-system,bootindex=0", argv)

    def test_a_profile_beside_the_base_gives_its_disk_card_and_smbios(self):
        with open(os.path.join(self.dir, "base2-hardware.json"), "w") as fh:
            fh.write('{"disk_serial": "second", "nic_model": "e1000e", "mac": "52:54:00:00:00:02",'
                     ' "smbios": {"manufacturer": "Other"}}')
        hw = vm.hardware("base2.qcow2")
        self.assertEqual((hw["disk_serial"], hw["nic_model"], hw["mac"], hw["smbios"]),
                         ("second", "e1000e", "52:54:00:00:00:02", {"manufacturer": "Other"}))
        self.assertIn("virtio-blk-pci,drive=system,serial=second,bootindex=0",
                      vm.qemu_argv("t.qcow2", "t-vars.qcow2", 2, disk_serial=hw["disk_serial"]))
        with mock.patch.object(vm, "BASE", "base2.qcow2"), mock.patch.object(vm.VM, "key", return_value=self.dir + "/k"):
            with open(self.dir + "/k.pub", "w") as fh:
                fh.write("ssh-ed25519 AAAA test\n")
            machine = vm.VM(smbios={"serial": "S1"})
            nic = machine.channel_args()[1]
            smbios = machine.smbios_args()
        self.assertTrue(nic.startswith("user,model=e1000e,restrict=on,") and nic.endswith(",mac=52:54:00:00:00:02"), nic)
        self.assertEqual(smbios, ["-smbios", "type=1,manufacturer=Other,serial=S1"])
