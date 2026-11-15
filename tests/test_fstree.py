import os
import shutil
import tempfile
import unittest

import helpers
from helpers import make_tree
from smartsnap import fstree


class CompareTreesTests(helpers.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.a = os.path.join(self._tmp.name, "a")
        self.b = os.path.join(self._tmp.name, "b")
        os.mkdir(self.a)
        make_tree(self.a)
        shutil.copytree(self.a, self.b, symlinks=True)

    def tearDown(self):
        self._tmp.cleanup()

    def test_equal(self):
        self.assertEqual(fstree.compare_trees(self.a, self.b), [])

    def test_missing_and_extra(self):
        os.remove(os.path.join(self.b, "deep", "er", "c"))
        open(os.path.join(self.b, "extra"), "w").close()
        d = fstree.compare_trees(self.a, self.b)
        self.assertIn("only in the original: deep/er/c", d)
        self.assertIn("only in the copy: extra", d)

    def test_size_mtime_mode(self):
        p = os.path.join(self.b, "a.txt")
        with open(p, "w") as fh:
            fh.write("hello!")
        self.assertIn("a.txt: size differs", fstree.compare_trees(self.a, self.b))
        shutil.copytree(self.a, self.b + "2", symlinks=True)
        os.utime(os.path.join(self.b + "2", "a.txt"), ns=(5, 1700000000000000000))
        self.assertIn("a.txt: mtime_ns differs", fstree.compare_trees(self.a, self.b + "2"))
        os.chmod(os.path.join(self.b + "2", "deep", "b.bin"), 0o644)
        self.assertIn("deep/b.bin: mode differs", fstree.compare_trees(self.a, self.b + "2"))

    def test_symlink_target(self):
        os.remove(os.path.join(self.b, "link"))
        os.symlink("deep", os.path.join(self.b, "link"))
        self.assertIn("link: target differs", fstree.compare_trees(self.a, self.b))

    def test_type_change(self):
        p = os.path.join(self.b, "empty")
        os.rmdir(p)
        open(p, "w").close()
        self.assertIn("empty: type differs", fstree.compare_trees(self.a, self.b))

    def test_top_directory_mode_and_not_its_time(self):
        os.utime(self.b, ns=(5, 1))
        self.assertEqual(fstree.compare_trees(self.a, self.b), [])
        os.chmod(self.b, 0o700)
        self.assertIn(". : mode differs".replace(" :", ":"), fstree.compare_trees(self.a, self.b))

    def test_xattr_difference(self):
        try:
            os.setxattr(os.path.join(self.a, "a.txt"), "user.t", b"1")
        except OSError:
            self.skipTest("no user xattrs on this filesystem")
        self.assertIn("a.txt: xattrs differs", fstree.compare_trees(self.a, self.b))

    def test_symlink_time_is_ignored(self):
        os.utime(os.path.join(self.b, "link"), ns=(1, 1), follow_symlinks=False)
        self.assertEqual(fstree.compare_trees(self.a, self.b), [])

    def test_output_is_limited(self):
        for i in range(30):
            open(os.path.join(self.b, "x%d" % i), "w").close()
        d = fstree.compare_trees(self.a, self.b, limit=5)
        self.assertEqual(len(d), 6)
        self.assertIn("more", d[-1])

if __name__ == "__main__":
    unittest.main()
