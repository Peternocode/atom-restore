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


class WriteNewTests(helpers.World):
    def test_creates_the_file_and_the_umask_still_applies(self):
        target = self.path("/x")
        old = os.umask(0o077)
        try:
            files.write_new(target, b"data", 0o644)
        finally:
            os.umask(old)
        with open(target, "rb") as fh:
            self.assertEqual(fh.read(), b"data")
        self.assertEqual(stat.S_IMODE(os.stat(target).st_mode), 0o600)  # the umask may only take permissions away

    def test_an_existing_file_is_never_overwritten(self):
        target = self.put("/x", "mine")
        with self.assertRaises(FileExistsError):
            files.write_new(target, b"theirs")
        self.assertEqual(self.read("/x"), "mine")


class BuiltFileTests(helpers.TestCase):
    """The one answer to "was this run started from the built single file, and where is it" (E.10, ADR-0092)."""

    def test_a_zipapp_is_the_built_file_by_its_real_path_and_anything_else_is_not(self):
        import tempfile
        import zipfile
        with tempfile.TemporaryDirectory() as tmp:
            built = os.path.join(tmp, "atom-restore")
            with open(built, "wb") as fh:
                fh.write(b"#!/usr/bin/env python3\n")
            with zipfile.ZipFile(built, "a") as z:
                z.writestr("__main__.py", "")
            link = os.path.join(tmp, "link")
            os.symlink(built, link)
            script = os.path.join(tmp, "script")
            with open(script, "w") as fh:
                fh.write("#!/usr/bin/env python3\n")
            self.assertEqual(files.built_file(built), os.path.realpath(built))
            self.assertEqual(files.built_file(link), os.path.realpath(built))
            for other in (script, tmp, os.path.join(tmp, "absent"), ""):
                with self.subTest(argv0=other):
                    self.assertIsNone(files.built_file(other))


if __name__ == "__main__":
    unittest.main()
