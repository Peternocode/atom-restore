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


class WritesTests(helpers.TestCase):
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


if __name__ == "__main__":
    unittest.main()
