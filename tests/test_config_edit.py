import os
import tempfile
import unittest

import fuzz
import helpers
from smartsnap import config, config_edit, errors

POOL = helpers.POOL


A = "aaaaaaaa-0000-4000-8000-000000000001"
B = "bbbbbbbb-0000-4000-8000-000000000002"
FS = "cccccccc-0000-4000-8000-000000000003"


class RemoveTargetTests(helpers.TestCase):
    """`disk remove` (5.2): only the named [[target]] table goes; the person's other lines stay."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self._tmp.name, "config.toml")

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, text):
        with open(self.path, "w") as fh:
            fh.write(text)

    def read(self):
        with open(self.path) as fh:
            return fh.read()

    def target(self, uuid, name, comment=""):
        return '[[target]]%s\nluks_uuid = "%s"\nbtrfs_uuid = "%s"\nname = "%s"\n' % (comment, uuid, FS, name)

    def test_a_table_between_others_and_the_exclusions_stay(self):
        exclude = '[[exclude]]\npath = "/var/home/p/VMs"  # mine\nnocow = true\n'
        self.write('user = "p"\n\n' + self.target(A, "a", "  # the old one") + "\n" + exclude + "\n" + self.target(B, "b"))
        config_edit.remove_target_from_config(self.path, A.upper())
        self.assertEqual(self.read(), 'user = "p"\n\n' + exclude + "\n" + self.target(B, "b"))

    def test_the_last_table_goes_with_its_blank_line(self):
        self.write('user = "p"\n\n' + self.target(A, "a") + "\n" + self.target(B, "b"))
        config_edit.remove_target_from_config(self.path, B)
        self.assertEqual(self.read(), 'user = "p"\n\n' + self.target(A, "a"))

    def test_not_exactly_one_table_is_left_to_the_person(self):
        for text in ('user = "p"\n', self.target(A, "a") + "\n" + self.target(A, "again")):
            self.write(text)
            with self.assertRaises(errors.Failure) as cm:
                config_edit.remove_target_from_config(self.path, A)
            self.assertIn("edit it by hand", str(cm.exception))
            self.assertEqual(self.read(), text)


class ConfigAppendTests(helpers.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self._tmp.name, "etc", "smartsnap", "config.toml")

    def tearDown(self):
        self._tmp.cleanup()

    def read(self):
        with open(self.path) as fh:
            return fh.read()

    def test_creates_file_and_directory(self):
        self.assertTrue(config_edit.append_exclude_to_config(self.path, "/h/VM", True))
        self.assertIn('path = "/h/VM"\nnocow = true', self.read())

    def test_is_idempotent(self):
        config_edit.append_exclude_to_config(self.path, "/h/VM", False)
        self.assertFalse(config_edit.append_exclude_to_config(self.path, "/h/VM", False))
        self.assertEqual(self.read().count("[[exclude]]"), 1)

    def test_keeps_existing_content_and_adds_a_missing_newline(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "w") as fh:
            fh.write('user = "pedro"')  # no trailing newline
        config_edit.append_exclude_to_config(self.path, "/h/A", False)
        config_edit.append_exclude_to_config(self.path, "/h/B", True)
        text = self.read()
        self.assertTrue(text.startswith('user = "pedro"\n'))
        self.assertEqual(text.count("[[exclude]]"), 2)

    def test_result_is_valid_toml_even_for_odd_names(self):
        try:
            import tomllib  # noqa: F401 (only its presence matters)
        except ImportError:
            self.skipTest("tomllib needs Python 3.11")
        odd = '/h/with "quote" and \\ backslash/ünï'
        config_edit.append_exclude_to_config(self.path, odd, False)
        config_edit.append_exclude_to_config(self.path, "/h/B", True)
        c = config.load_config(self.path)
        self.assertEqual([(e.path, e.nocow) for e in c.excludes], [(odd, False), ("/h/B", True)])

    def test_replaced_atomically_keeping_the_mode(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "w") as fh:
            fh.write('# mine\nuser = "pedro"\n')
        os.chmod(self.path, 0o600)
        inode = os.stat(self.path).st_ino
        config_edit.append_exclude_to_config(self.path, "/h/A", False)
        st = os.stat(self.path)
        self.assertNotEqual(st.st_ino, inode)  # a new file took the name: no reader sees half an append
        self.assertEqual(st.st_mode & 0o777, 0o600)
        self.assertTrue(self.read().startswith('# mine\nuser = "pedro"\n'))
        self.assertEqual(os.listdir(os.path.dirname(self.path)), ["config.toml"])

    def test_an_edit_that_would_make_the_file_invalid_is_not_written(self):
        os.makedirs(os.path.dirname(self.path))
        with open(self.path, "w") as fh:
            fh.write("[check]\n")  # an open table: appended keys would land in it
        before = self.read()
        with self.assertRaises(errors.Failure):
            config_edit.edit_config(self.path, 'min_free_local_gib = 1\nbogus = 1\n')
        self.assertEqual(self.read(), before)
        self.assertEqual(os.listdir(os.path.dirname(self.path)), ["config.toml"])



class ConfigKeysTests(helpers.TestCase):
    WANTED = {"pool": POOL, "subvolumes": ["home", "var"], "user": "pedro"}

    def plan(self, text, wanted=None):
        return config_edit.plan_missing_keys(text, wanted or self.WANTED, "config.toml")

    def test_new_file(self):
        text, added = self.plan(None)
        self.assertEqual(added, ["pool", "subvolumes", "user"])
        self.assertTrue(text.startswith("# smartsnap configuration."))
        self.assertIn('subvolumes = ["home", "var"]', text)
        self.assertIn("# [mirror]", text)
        self.assertNotIn("[budget]", text)

    def test_nothing_missing(self):
        self.assertEqual(self.plan('pool = "/x"\nsubvolumes = ["a"]\nuser = "u"\n'), (None, []))

    def test_inserted_before_the_first_table_and_comments_kept(self):
        text, added = self.plan('# top\n\n# about the table\n[check]\nmin_free_local_gib = 10\n')
        self.assertEqual(added, ["pool", "subvolumes", "user"])
        self.assertTrue(text.startswith("# top\n"))
        self.assertLess(text.index('user = "pedro"'), text.index("[check]"))
        self.assertIn('[check]\nmin_free_local_gib = 10\n', text)

    def test_appended_when_there_is_no_table(self):
        text, _ = self.plan('user = "pedro"')  # no trailing newline
        self.assertTrue(text.startswith('user = "pedro"\npool = '))

    def test_existing_values_are_never_changed(self):
        text, added = self.plan('pool = "/other"\n')
        self.assertEqual(added, ["subvolumes", "user"])
        self.assertIn('pool = "/other"', text)

    def test_a_table_header_inside_a_string_cannot_fool_it(self):
        with self.assertRaises(errors.Failure) as cm:
            self.plan('note = """\n[fake]\n"""\n')
        self.assertIn("nothing was changed", str(cm.exception))

    def test_result_must_still_be_a_valid_configuration(self):
        with self.assertRaises(errors.Failure):
            self.plan('subvolumes = ["home"]\n', {"user": "not a user name!"})

    def test_toml_values(self):
        self.assertEqual(config_edit.toml_value("a\"b\\c"), '"a\\"b\\\\c"')
        self.assertEqual(config_edit.toml_value(["a", "b"]), '["a", "b"]')
        self.assertEqual((config_edit.toml_value(True), config_edit.toml_value(7)), ("true", "7"))
        with self.assertRaises(TypeError):
            config_edit.toml_value(1.5)

class FuzzTests(helpers.TestCase):
    """Broken versions of real input give a result or an error for the person, never a crash (fuzz.py, E.15)."""

    def test_broken_input_never_crashes_a_reader(self):
        found = fuzz.module_failures("config_edit")
        self.assertTrue(found)
        for name, crashes in found.items():
            self.assertEqual([(t[:120], repr(e)) for t, e in crashes[:3]], [], name)


if __name__ == "__main__":
    unittest.main()
