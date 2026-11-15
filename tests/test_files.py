import os
import stat
import unittest
from unittest import mock

import helpers
from smartsnap import files


class AtomicWriteTests(helpers.World):
    def test_writes_the_data_with_the_mode_whatever_the_umask(self):
        target = self.path("/etc/x.conf")
        os.makedirs(os.path.dirname(target))
        old = os.umask(0o077)
        try:
            files.atomic_write(target, b"data\n", 0o644)
        finally:
            os.umask(old)
        with open(target, "rb") as fh:
            self.assertEqual(fh.read(), b"data\n")
        self.assertEqual(stat.S_IMODE(os.stat(target).st_mode), 0o644)
        self.assertEqual(os.listdir(os.path.dirname(target)), ["x.conf"])  # no temporary file left

    def test_a_failure_keeps_the_old_file_and_leaves_no_temporary_one(self):
        target = self.put("/etc/x.conf", "old\n")
        with mock.patch.object(files.os, "rename", side_effect=OSError(28, "No space left on device")):
            with self.assertRaises(OSError):
                files.atomic_write(target, b"new\n", 0o644)
        self.assertEqual(self.read("/etc/x.conf"), "old\n")
        self.assertEqual(os.listdir(os.path.dirname(target)), ["x.conf"])


if __name__ == "__main__":
    unittest.main()
