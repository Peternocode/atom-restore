"""The spec is the source of truth; these tests keep the code and the spec from drifting apart (E.15).

Each test reads the expected value out of the spec (`spec/`) and compares it with what the code does. When
one of them fails, either the code broke the contract, or the contract changed and the spec was not updated:
decide which, and change that one.
"""
import argparse
import ast
import io
import json
import os
import re
import tokenize
import unittest

import helpers
from helpers import code_blocks, spec_section
from smartsnap import cli, config, differences, errors, render, target

# Accepted by every command (E.4); section 8 writes them only where they matter.
GLOBAL_OPTIONS = {"-h", "--help", "-v", "--verbose", "--dry-run"}
# Not part of the contract of section 8: started by a unit only (E.8).
HIDDEN_COMMANDS = {("notify",)}


def spec_commands():
    """{("disk", "enroll"): (number of positional arguments, {options})} from the block of section 8."""
    found = {}
    block = code_blocks(spec_section("## 8."))[0][1]
    for line in block.splitlines():
        assert line.startswith("atom-restore "), line
        for alternative in line[len("atom-restore "):].split(" | "):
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

    def test_a_heading_starts_its_own_line_after_an_empty_one(self):
        """A heading glued to the end of a line is no heading, and nothing that refers to it would notice (found
        2026-11-27: `### 10.1` had been appended to the row of M13 by an edit that lost a newline)."""
        for path in helpers.spec_files():
            fenced, previous = False, ""
            with open(path, encoding="utf-8") as fh:
                for number, line in enumerate(fh, 1):
                    if line.startswith("```"):
                        fenced = not fenced
                    if not fenced:
                        self.assertNotRegex(line, r"^[^#\n].*#{2,4} (\d|[A-E]\.\d|Appendix)", "%s:%d" % (path, number))
                        if line.startswith("#") and number > 1:
                            self.assertEqual(previous.strip(), "", "%s:%d: no empty line before" % (path, number))
                    previous = line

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



# The example of E.22: an exclusion, a subvolume of another program, and sizes as `send` measures them (E.23)
README_SUBVOLUMES = [{"subvolume": "home", "path": "pedro/.cache"}, {"subvolume": "var", "path": "lib/machines"}]
README_SIZES = {("subvolume", "/var/home/pedro/.cache"): 2254857830, ("subvolume", "/var/lib/machines"): 4096,
                ("var", "caches and temporary files"): 429916160, ("var", "the state of systemd"): 3145728,
                ("var", "the state of the image's updater"): 1048576, ("var", "network leases"): 8192,
                ("var", "the record of the installation"): 524288, ("var", "the identity of the network"): 4096,
                ("var", "the pairings of this computer's hardware"): 12288, ("var", "the drift of the clock"): 4096,
                ("var", "the checksum of authselect"): 4096}


class DiskReadmeContract(helpers.TestCase):
    """E.22 shows README.txt for `user = "pedro"` and the disk named there; the code renders the same bytes."""

    def test_the_readme_is_the_one_in_the_spec(self):
        blocks = {before: text for before, text in code_blocks(spec_section("### E.22"))}
        expected = blocks["`README.txt`:"]
        uuid = re.search(r"/dev/disk/by-uuid/([0-9a-f-]{36})", expected).group(1)
        name = re.search(r'backup disk "([^"]+)"', expected).group(1)
        newest = re.search(r"bazzite_home/(home\.\d{8}T\d{4})/", expected).group(1)
        image = re.search(r"on a system with the image (\S+)\.\n", expected).group(1)
        cfg = config.Config(user="pedro", excludes=[config.Exclude(path="/var/home/pedro/.cache")])
        found = differences.rows(cfg, README_SUBVOLUMES, README_SIZES)
        self.assertEqual(target.readme_text(cfg, uuid, name, newest, image, differences.lines(found, True)), expected)


# --- references between the spec and the code (2026-11-24): a reference that leads nowhere fails --------------

# Where the Python of the project is; a module is named by its file name, which is unique across these.
CODE_DIRS = ("src/smartsnap", "tests", "tools", "vmtests")
# `<module>.<name>` in the spec that is not code: a file of that name, or a key that only looks like one.
NOT_CODE_SUFFIXES = {"py", "toml", "json", "tar", "md", "conf", "log", "txt", "service", "timer"}
NOT_CODE = {"vm.swappiness"}  # the sysctl, not tools/vm.py
SPEC_REF = re.compile(r"`([a-z_][a-z0-9_]*)\.([A-Za-z_][A-Za-z0-9_]*)(?:\([^`]*\))?`")
# A section in a comment or a string: E.10, Q22, D9, "spec 5.5", "(7.6)" or "(7.6, ...". Step names such as A6 or B9
# are not sections.
CODE_REF = re.compile(r"\b(E\.[0-9]+|Q[0-9]+|D[0-9]+)\b|\bspec (?:section )?([0-9]+(?:\.[0-9]+)?)\b|\(([0-9]+\.[0-9]+)[,)]")


def code_modules():
    """{module name: path} of every Python file of the project."""
    found = {}
    for d in CODE_DIRS:
        for name in sorted(os.listdir(os.path.join(helpers.ROOT, d))):
            if name.endswith(".py"):
                assert name[:-3] not in found, "two modules named %s" % name
                found[name[:-3]] = os.path.join(helpers.ROOT, d, name)
    return found


def defined_names(path):
    """The functions, classes and assigned names that the file itself defines (not what it imports: the spec names
    a function by the module that owns it)."""
    with open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
                names |= {n.id for n in ast.walk(target) if isinstance(n, ast.Name)}
    return names


def spec_code_references(text):
    """(module, name) of every `module.name` in the text whose module is one of the project."""
    modules = code_modules()
    for m in SPEC_REF.finditer(text):
        if m.group(1) in modules and m.group(2) not in NOT_CODE_SUFFIXES and "%s.%s" % m.groups() not in NOT_CODE:
            yield m.groups()


def spec_section_ids():
    """The numbers of the headings (7.6, E.10, appendix B) and the rows of the decisions and questions (D9, Q22)."""
    ids = set()
    for line in helpers.spec_lines():
        m = re.match(r"#+ (?:Appendix )?([0-9]+(?:\.[0-9]+)*|[A-E](?:\.[0-9]+)?)[.\s]", line)
        ids |= {m.group(1)} if m else set()
        m = re.match(r"\| ([DQ][0-9]+) \|", line)
        ids |= {m.group(1)} if m else set()
    with open(os.path.join(helpers.SPEC_DIR, "data", "questions.json"), encoding="utf-8") as fh:
        ids |= {q["id"] for q in json.load(fh)["questions"]}  # section 11 (ADR-0081)
    return ids


def code_section_references(source):
    """(line, section) of every reference to a section in the comments and strings of the source."""
    for tok in tokenize.generate_tokens(io.StringIO(source).readline):
        if tok.type in (tokenize.COMMENT, tokenize.STRING):
            for m in CODE_REF.finditer(tok.string):
                yield tok.start[0] + m.string.count("\n", 0, m.start()), m.group(1) or m.group(2) or m.group(3)


class References(helpers.TestCase):
    def test_every_function_the_spec_names_exists_in_its_module(self):
        modules, names = code_modules(), {}
        for path in helpers.spec_files() + helpers.spec_data_files():
            with open(path, encoding="utf-8") as fh:
                for module, name in spec_code_references(fh.read()):
                    defined = names.setdefault(module, defined_names(modules[module]))
                    self.assertTrue(name in defined, "%s names `%s.%s`, which %s.py does not define"
                                  % (os.path.basename(path), module, name, module))

    def test_every_section_the_code_names_exists_in_the_spec(self):
        ids = spec_section_ids()
        for path in code_modules().values():
            with open(path, encoding="utf-8") as fh:
                for line, ref in code_section_references(fh.read()):
                    self.assertIn(ref, ids, "%s:%d refers to section %s of the spec, which does not exist"
                                  % (os.path.relpath(path, helpers.ROOT), line, ref))

    def test_the_checks_find_what_they_are_for(self):
        """Not vacuous: real references are found, and a wrong one would be told apart."""
        self.assertIn(("snapshots", "choose_snapshot"), set(spec_code_references("`snapshots.choose_snapshot`")))
        self.assertEqual(list(spec_code_references("`config.toml`, `vm.swappiness`, `ctx.cfg`")), [])
        self.assertNotIn("mv_has_exchange", defined_names(code_modules()["exclude"]))  # imported there, not defined
        ids = spec_section_ids()
        self.assertTrue({"7.6", "E.10", "D9", "Q22", "8", "B"} <= ids, ids)
        found = [r for _, r in code_section_references('# spec 5.5, E.16 and (7.6)\nx = "Q22"\ny = 2.0  # (A6, B9)\n')]
        self.assertEqual(found, ["5.5", "E.16", "7.6", "Q22"])


# --- from the spec to the tests (2026-11-24): every step and every named test has a test that names it ---------

def files_of_tests(*dirs):
    found = {}
    for d in dirs:
        for name in sorted(os.listdir(os.path.join(helpers.ROOT, d))):
            if name.endswith(".py"):
                with open(os.path.join(helpers.ROOT, d, name), encoding="utf-8") as fh:
                    found["%s/%s" % (d, name)] = fh.read()
    return found


def restore_steps():
    """{step: action} of the step tables of section 7 (`| A4 | Layer the recorded packages ... |`)."""
    return dict(re.findall(r"^\| ([A-C][0-9]+) \| ([^|]*)\|", spec_section("## 7."), re.M))


def named_tests():
    """The ids of the table of section 9 (T-swap, T-full, ...)."""
    return re.findall(r"^\| (T-[a-z0-9-]+) \|", spec_section("## 9."), re.M)


def recorded_result(tid):
    """A dated result of a test on the host or a measurement: the id, then "pass" or "measured" in the same sentence
    or row, in the plan or a note."""
    pattern = re.compile(r"%s\b[^.|]*(?:\bpass|\bmeasured)" % re.escape(tid))
    return any(pattern.search(line) for line in helpers.spec_lines())


# The budget of the mandatory read (ADR-0045, H1): the files CLAUDE.md asks to read at the start of every session.
# 47 634 bytes when it was set (2026-11-27, after the chronicles went to history/plan.md, ADR-0046), from 79 KB.
MANDATORY_READ_BUDGET = 50000


class MandatoryRead(helpers.TestCase):
    def test_the_files_read_at_the_start_of_every_session_stay_within_their_budget(self):
        with open(os.path.join(helpers.ROOT, "CLAUDE.md"), encoding="utf-8") as fh:
            first_rule = fh.read().split("\n- ", 2)[1]
        files = re.findall(r"`(spec/[\w./-]+\.md)`", first_rule)
        self.assertEqual(len(files), 3, first_rule)
        size = sum(os.path.getsize(os.path.join(helpers.ROOT, f)) for f in files)
        self.assertLessEqual(size, MANDATORY_READ_BUDGET, "the mandatory read grew to %d bytes: move what is not "
                                                          "needed in every session behind the index" % size)


class ModulesNameTheirNotes(helpers.TestCase):
    def test_the_docstring_of_each_module_names_the_note_that_describes_it(self):
        """The table of notes of spec/README.md says which note describes a module; the module says it too, at the top,
        so that reading the module leads to the note (ADR-0047)."""
        with open(os.path.join(helpers.SPEC_DIR, "README.md"), encoding="utf-8") as fh:
            rows = re.findall(r"^\| `e(\d+)-[\w-]+\.md` \| [^|]+ \| ([^|]+) \|", fh.read(), re.M)
        missing = []
        for number, modules in rows:
            for module in re.findall(r"`(\w+)`", modules):
                path = os.path.join(helpers.ROOT, "src", "smartsnap", module + ".py")
                if not os.path.isfile(path):
                    continue  # a name of the column that is not a module (`tools/vm.py`, a command)
                with open(path, encoding="utf-8") as fh:
                    doc = ast.get_docstring(ast.parse(fh.read())) or ""
                if not re.search(r"\bE\.%d\b" % int(number), doc):
                    missing.append("%s: E.%d" % (module, int(number)))
        self.assertEqual(missing, [])


class SpecToTests(helpers.TestCase):
    """The spec is where the tests start: a step of the restore that no unit test names, or a named test that is
    neither in a test file nor recorded as passed on the host, fails here (spec E.15)."""

    def test_every_step_of_the_restore_is_named_by_a_unit_test(self):
        tests = files_of_tests("tests")
        for step, action in restore_steps().items():
            if action.strip().startswith("Deferred"):
                continue
            named = [p for p, text in tests.items() if p != "tests/test_spec.py" and re.search(r"\b%s\b" % step, text)]
            self.assertTrue(named, "step %s of section 7 is named by no unit test" % step)

    def test_every_named_test_is_in_a_test_file_or_recorded_as_passed(self):
        tests = files_of_tests("tests", "vmtests")
        for tid in named_tests():
            named = [p for p, text in tests.items() if p != "tests/test_spec.py" and re.search(r"\b%s\b" % re.escape(tid), text)]
            self.assertTrue(named or recorded_result(tid), "%s of section 9 is in no test file and has no recorded "
                            "result in the spec" % tid)

    def test_the_index_names_every_test_that_reads_a_section(self):
        """The column "Read by a test" of spec/README.md: a test that takes a section as its expected values is named
        in the row of the file that holds it."""
        with open(os.path.join(helpers.SPEC_DIR, "README.md"), encoding="utf-8") as fh:
            rows = {m.group(1): m.group(2) for m in re.finditer(r"^\| `([\w.-]+\.md)` \|.*\|([^|]*)\|$", fh.read(), re.M)}
        headings = {}
        for f in helpers.spec_files():
            with open(f, encoding="utf-8") as fh:
                headings.update((line.rstrip("\n"), os.path.basename(f)) for line in fh if line.startswith("#"))
        checked = set()
        for path, text in files_of_tests("tests").items():
            for heading in set(re.findall(r'spec_section\("([^"]+)"\)', text)) - {"heading"}:
                holder = next(f for h, f in headings.items() if h.startswith(heading))
                checked.add(holder)
                self.assertIn("`%s`" % os.path.basename(path), rows[holder],
                              "%s reads %s of %s; the index does not say so" % (path, heading, holder))
        self.assertTrue({"08-cli.md", "e10-code-layout.md", "e08-generated-files.md"} <= checked, checked)

    def test_the_lists_are_read_from_the_spec(self):
        steps = restore_steps()
        self.assertTrue({"A1", "A4", "B7", "B9", "C2", "C5"} <= set(steps), steps)
        self.assertTrue(steps["C3"].strip().startswith("Deferred"))
        self.assertTrue({"T-swap", "T-full", "T-mirror", "T-exclude-guard"} <= set(named_tests()))
        self.assertFalse(recorded_result("T-no-such-test"))


if __name__ == "__main__":
    unittest.main()
