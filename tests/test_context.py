import os
import tempfile
import unittest

from helpers import TestCase
from smartsnap import context, errors


class HostTests(TestCase):
    def test_read_text_missing_is_none(self):
        self.assertIsNone(context.Host("/").read_text("/nonexistent/file"))

    def test_permission_denied(self):
        if os.geteuid() == 0:
            self.skipTest("root can read everything")
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "secret")
            with open(p, "w") as fh:
                fh.write("x")
            os.chmod(p, 0)
            h = context.Host("/")
            with self.assertRaises(errors.Failure):
                h.read_text(p)
            self.assertIsNone(h.read_text(p, soft=True))

if __name__ == "__main__":
    unittest.main()
