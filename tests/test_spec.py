"""The spec is the source of truth; these tests keep the code and the spec from drifting apart (E.15).

Each test reads the expected value out of the spec (`spec/`) and compares it with what the code does. When
one of them fails, either the code broke the contract, or the contract changed and the spec was not updated:
decide which, and change that one.
"""
import argparse
import os
import re
import unittest

import helpers
from helpers import code_blocks, spec_section
from smartsnap import cli, config, errors, render, target

# Accepted by every command (E.4); section 8 writes them only where they matter.
GLOBAL_OPTIONS = {"-h", "--help", "-v", "--verbose", "--dry-run"}
# Not part of the contract of section 8: started by a unit only (E.8).
HIDDEN_COMMANDS = {("notify",)}


def spec_commands():
    """{("disk", "enroll"): (number of positional arguments, {options})} from the block of section 8."""
    found = {}
    block = code_blocks(spec_section("## 8."))[0][1]
    for line in block.splitlines():
        assert line.startswith("smartsnap "), line
        for alternative in line[len("smartsnap "):].split(" | "):
            words = alternative.split()
            name = []
            while words and re.fullmatch(r"[a-z]+", words[0]):
                name.append(words.pop(0))
            rest = " ".join(words)
            found[tuple(name)] = (len(re.findall(r"<[^>]+>", rest)), set(re.findall(r"--[a-z-]+", rest)))
    return found


def parser_commands(parser=None, prefix=()):
    """The same shape, read from the argument parser. Options hidden from --help are for the tests only."""
    parser = parser or cli.build_parser()
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            for name, sub in action.choices.items():
                yield from parser_commands(sub, prefix + (name,))
            return
    shown = [a for a in parser._actions if a.help != argparse.SUPPRESS]
    options = {o for a in shown for o in a.option_strings if o.startswith("--")}
    yield prefix, (len([a for a in shown if not a.option_strings]), options)


class SpecLayout(helpers.TestCase):
    """The spec is split into files (spec/README.md); these keep the split from rotting."""

    def test_the_index_lists_every_file_and_only_those(self):
        with open(os.path.join(helpers.SPEC_DIR, "README.md"), encoding="utf-8") as fh:
            listed = set(re.findall(r"^\| `([\w.-]+\.md)` \|", fh.read(), re.M))
        on_disk = {os.path.basename(p) for p in helpers.spec_files()} - {"README.md"}
        self.assertEqual(listed, on_disk)

    def test_no_heading_is_in_two_places(self):
        seen = {}
        for path in helpers.spec_files():
            fenced = False
            with open(path, encoding="utf-8") as fh:
                for line in fh:
                    if line.startswith("```"):
                        fenced = not fenced
                    if not fenced and line.startswith("#"):
                        key = line.strip()
                        self.assertNotIn(key, seen, "%s is in %s and in %s" % (key, seen.get(key), path))
                        seen[key] = path

    def test_a_note_file_holds_the_note_its_name_says(self):
        for path in helpers.spec_files():
            name = os.path.basename(path)
            m = re.fullmatch(r"e(\d\d)-.*\.md", name)
            if m:
                with open(path, encoding="utf-8") as fh:
                    self.assertTrue(fh.readline().startswith("### E.%d " % int(m.group(1))), name)


class CommandLineContract(helpers.TestCase):
    def test_the_commands_are_those_of_section_8(self):
        code = dict(parser_commands())
        self.assertEqual(set(code) - HIDDEN_COMMANDS, set(spec_commands()))

    def test_their_arguments_and_options_are_those_of_section_8(self):
        code = dict(parser_commands())
        for name, (positionals, options) in spec_commands().items():
            self.assertEqual(code[name][0], positionals, "positional arguments of %s" % " ".join(name))
            self.assertEqual(code[name][1] - GLOBAL_OPTIONS, options - GLOBAL_OPTIONS, "options of %s" % " ".join(name))

    def test_the_exit_codes_are_those_of_section_8(self):
        sentence = re.search(r"^Exit codes: (.*)$", spec_section("## 8."), re.M).group(1)
        in_spec = {int(n) for n in re.findall(r"`(\d)`", sentence)}
        in_code = {v for k, v in vars(errors).items() if k.startswith("EXIT_")}
        self.assertEqual(in_code, in_spec)


class GeneratedFilesContract(helpers.TestCase):
    """E.8 shows every generated file "with the default configuration and one enrolled disk"."""

    def in_spec(self):
        return {m.group(1): text for before, text in code_blocks(spec_section("### E.8"))
                for m in [re.fullmatch(r"`(/[^`]+)`:", before)] if m}

    def test_the_text_of_every_generated_file_is_the_one_in_the_spec(self):
        expected = self.in_spec()
        uuid = re.search(r'ENV\{ID_FS_UUID\}=="([0-9a-f-]+)"', expected[render.UDEV_RULE_PATH]).group(1)
        disk = config.Target(uuid, "fb6940c7-716a-4e33-8975-a1384c9c7ae1", "disk-a")
        rendered = render.render_all(config.Config(targets=[disk]))
        self.assertEqual(sorted(rendered), sorted(expected))
        for path in sorted(expected):
            self.assertEqual(rendered[path], expected[path], path)



class DiskReadmeContract(helpers.TestCase):
    """E.22 shows README.txt for `user = "pedro"` and the disk named there; the code renders the same bytes."""

    def test_the_readme_is_the_one_in_the_spec(self):
        blocks = {before: text for before, text in code_blocks(spec_section("### E.22"))}
        expected = blocks["`README.txt`:"]
        uuid = re.search(r"/dev/disk/by-uuid/([0-9a-f-]{36})", expected).group(1)
        name = re.search(r'backup disk "([^"]+)"', expected).group(1)
        newest = re.search(r"bazzite_home/(home\.\d{8}T\d{4})/", expected).group(1)
        self.assertEqual(target.readme_text(config.Config(user="pedro"), uuid, name, newest), expected)

if __name__ == "__main__":
    unittest.main()
