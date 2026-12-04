"""The recipe of the manifest of `home` (5.9, E.22, ADR-0088), run for real with the standard tools of the host on a
small tree: a copy made as `cp -a` makes it is the same, a change of content, mode or attribute is a line of `diff`."""
import os
import shutil
import subprocess
import unittest

import helpers
from smartsnap import errors, home_manifest, runner

TOOLS = ("sh", "find", "sort", "xargs", "sha256sum", "getfattr", "setfattr")


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS), "the standard tools of the recipe are not all here")
class Recipe(helpers.World):
    def setUp(self):
        super().setUp()
        self.tmp = self.root
        tree = self.tree = os.path.join(self.tmp, "home")
        os.makedirs(os.path.join(tree, "pedro", "Документы"))
        with open(os.path.join(tree, "pedro", "Документы", "a file"), "w") as fh:
            fh.write("one\n")
        os.symlink("Документы/a file", os.path.join(tree, "pedro", "link"))
        subprocess.run(["setfattr", "-n", "user.tag", "-v", "red", os.path.join(tree, "pedro", "Документы", "a file")],
                       check=True)

    def manifest(self, tree):
        out = "/" + os.path.basename(tree) + ".txt"
        home_manifest.make(self.make_ctx(runner.Runner()), "/" + os.path.basename(tree), out)
        with open(self.path(out), encoding="utf-8") as fh:
            return fh.read()

    def copy(self):
        copy = os.path.join(self.tmp, "copy")
        subprocess.run(["cp", "-a", self.tree, copy], check=True)
        return copy

    def test_every_part_lists_the_entries_by_path(self):
        text = self.manifest(self.tree)
        self.assertTrue(text.startswith("## atom-restore manifest 1\n"), text)
        self.assertIn("./pedro/Документы/a file f 0644 ", text)
        self.assertIn("./pedro/link -> Документы/a file\n", text)
        self.assertIn("  ./pedro/Документы/a file\n", text)  # the line of sha256sum
        self.assertIn('user.tag="red"', text)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "home.txt.part")))

    def test_a_copy_is_the_same_and_a_change_is_seen(self):
        copy = self.copy()
        self.assertEqual(self.manifest(copy), self.manifest(self.tree))
        changed = os.path.join(copy, "pedro", "Документы", "a file")
        for change in (lambda: os.chmod(changed, 0o600),
                       lambda: subprocess.run(["setfattr", "-n", "user.tag", "-v", "blue", changed], check=True),
                       lambda: append(changed, "two\n")):
            with self.subTest(change=change):
                change()
                self.assertNotEqual(self.manifest(copy), self.manifest(self.tree))

    def test_a_tree_that_cannot_be_read_is_a_failure_and_no_file(self):
        with self.assertRaises(errors.Failure):
            self.manifest(os.path.join(self.tmp, "absent"))
        self.assertEqual(sorted(os.listdir(self.tmp)), ["home"])


def append(path, text):
    with open(path, "a") as fh:
        fh.write(text)


class Names(unittest.TestCase):
    def test_the_manifest_is_named_by_its_snapshot(self):
        self.assertEqual(home_manifest.snapshot_name("20261120T1200"), "home-savepoint.20261120T1200")
        self.assertEqual(home_manifest.file_name("20261120T1200"), "home-savepoint.20261120T1200.txt")


if __name__ == "__main__":
    unittest.main()
