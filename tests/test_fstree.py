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


class AllocatedTests(helpers.TestCase):
    """`fstree.allocated` counts as `du -sx` does (ADR-0070): allocated blocks, a hard link once."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def blocks(self, *paths):
        return sum(os.lstat(p).st_blocks * 512 for p in paths)

    def test_the_blocks_of_the_tree_and_of_its_top(self):
        os.mkdir(os.path.join(self.root, "d"))
        f = os.path.join(self.root, "d", "f")
        with open(f, "wb") as fh:
            fh.write(b"x" * 100000)
        self.assertEqual(fstree.allocated(self.root), self.blocks(self.root, os.path.join(self.root, "d"), f))

    def test_a_hard_link_is_counted_once(self):
        f = os.path.join(self.root, "f")
        with open(f, "wb") as fh:
            fh.write(b"x" * 100000)
        os.link(f, os.path.join(self.root, "g"))
        self.assertEqual(fstree.allocated(self.root), self.blocks(self.root, f))

    def test_a_missing_path_is_nothing_and_a_file_is_its_own_blocks(self):
        f = os.path.join(self.root, "f")
        with open(f, "wb") as fh:
            fh.write(b"x" * 5000)
        self.assertEqual((fstree.allocated(os.path.join(self.root, "none")), fstree.allocated(f)), (0, self.blocks(f)))


class SeenTests(helpers.TestCase):
    """The walks report what they have seen, for the line of a long step (ADR-0115)."""

    ENTRIES = 9  # below the top of `make_tree`: deep, deep/er, empty, a.txt, deep/b.bin, deep/er/c, link, dangling, hard

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.a = os.path.join(self._tmp.name, "a")
        os.mkdir(self.a)
        make_tree(self.a)

    def tearDown(self):
        self._tmp.cleanup()

    def count(self, walk):
        seen = []
        walk(seen.append)
        return sum(seen)

    def test_walk_tree_and_allocated_count_every_entry(self):
        self.assertEqual(self.count(lambda s: fstree.walk_tree(self.a, s)), self.ENTRIES)
        self.assertEqual(self.count(lambda s: fstree.allocated(self.a, s)), self.ENTRIES)

    def test_compare_trees_counts_both_sides(self):
        b = os.path.join(self._tmp.name, "b")
        shutil.copytree(self.a, b, symlinks=True)
        self.assertEqual(self.count(lambda s: fstree.compare_trees(self.a, b, seen=s)), 2 * self.ENTRIES)


if __name__ == "__main__":
    unittest.main()
