"""Rules of the code layout that spec E.10 states and that nothing else would notice being broken."""
import ast
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import tokenize
import unittest

import helpers
from smartsnap import __version__

PACKAGE = os.path.join(helpers.SRC, "smartsnap")
# Spec D8: what `list` and `restore path` are built from must run on any Linux with Python 3.9.
PORTABLE = {"errors", "runner", "parsers", "files", "store", "config", "context", "text", "activity", "snapshots",
            "restore_path"}


def modules():
    return sorted(f[:-3] for f in os.listdir(PACKAGE) if f.endswith(".py"))


def package_imports(name):
    with open(os.path.join(PACKAGE, name + ".py"), encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.level == 1:
                # a name that is not a module (`NAME`, `__version__`) is of the package itself
                found.update([node.module] if node.module else [a.name if a.name in modules() and not a.name.startswith("__")
                                                                else "__init__" for a in node.names])
            elif node.module and node.module.split(".")[0] == "smartsnap":
                found.add(node.module.split(".", 1)[1] if "." in node.module else "__init__")
    return found


def spec_module_table():
    """{module: names it may import, or None for "everything"} from the table of spec E.10."""
    text = helpers.spec_section("### E.10")
    core = set(re.findall(r"`(\w+)`", re.search(r'"Core" is ([^.]*)\.', text).group(1)))
    table = {}
    for name, uses in re.findall(r"^\s*\| `(\w+)` \|[^|]*\| ([^|]*) \|$", text, re.M):
        words = [w.strip() for w in uses.split(",") if w.strip() not in ("", "\u2014")]
        table[name] = None if words == ["everything"] else set().union(*[core if w == "core" else {w} for w in words], set())
    return table


def outside_imports(name):
    """{top-level module: imported at module level (True) or only inside a function (False)} of the imports that
    are not of the package itself."""
    with open(os.path.join(PACKAGE, name + ".py"), encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    found = {}

    def visit(node, top):
        for child in ast.iter_child_nodes(node):
            names = []
            if isinstance(child, ast.Import):
                names = [a.name.split(".")[0] for a in child.names]
            elif isinstance(child, ast.ImportFrom) and child.level == 0 and child.module:
                names = [child.module.split(".")[0]]
            for n in names:
                if n != "smartsnap":
                    found[n] = found.get(n, False) or top
            inner = isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda))
            visit(child, top and not inner)
    visit(tree, True)
    return found


def spec_command_owners():
    """{(command words): {owner modules}} from the table "Owners of external commands" of spec E.10."""
    text = helpers.spec_section("### E.10")
    rows = re.findall(r"^\s*\| `([^`]+)` \| (`\w+`(?:, `\w+`)*) \|$", text, re.M)
    return {tuple(cmd.split()): set(re.findall(r"`(\w+)`", owners)) for cmd, owners in rows}


def command_literals(name):
    """The leading string words of every list or tuple literal in the module: the argv of the commands it builds."""
    with open(os.path.join(PACKAGE, name + ".py"), encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    for node in ast.walk(tree):
        if isinstance(node, (ast.List, ast.Tuple)):
            words = []
            for elt in node.elts:
                if not (isinstance(elt, ast.Constant) and isinstance(elt.value, str)):
                    break
                words.append(elt.value)
            if words:
                yield node.lineno, tuple(words)


def name_written(source, name):
    """The lines of `source` where `name` is written, in any case, in a string, a docstring or a comment, also as a
    string joined from parts. An identifier (the import of the package) is not writing it, and neither is the one
    line that defines it, `NAME = "..."` at the top level."""
    tree = ast.parse(source)
    allowed = {n.value.lineno for n in tree.body if isinstance(n, ast.Assign)
               and [getattr(t, "id", None) for t in n.targets] == ["NAME"] and isinstance(n.value, ast.Constant)}
    found = {t.start[0] for t in tokenize.generate_tokens(io.StringIO(source).readline)
             if t.type != tokenize.NAME and name in t.string.lower()}
    found |= {n.lineno for n in ast.walk(tree)
              if isinstance(n, ast.Constant) and isinstance(n.value, (str, bytes)) and name in str(n.value).lower()}
    return sorted(found - allowed)


class LayoutTests(helpers.TestCase):
    def test_the_name_of_the_program_is_written_in_one_place(self):
        """E.10, ADR-0096: the program and `tools/build.py` write the name only where `NAME` is defined."""
        paths = [os.path.join(PACKAGE, m + ".py") for m in modules()] + [os.path.join(helpers.ROOT, "tools", "build.py")]
        for path in paths:
            with open(path, encoding="utf-8") as fh:
                source = fh.read()
            if path.endswith(os.sep + "__init__.py"):
                self.assertIn('\nNAME = "atom-restore"\n', source)
            else:
                self.assertNotRegex(source, r"(?m)^NAME\s*=", path)  # no second definition
            self.assertEqual(name_written(source, "atom-restore"), [], path)

    def test_the_name_check_finds_a_planted_name(self):
        planted = ('"""About Atom-Restore."""\n'
                   'A = "/var/lib/atom-restore/x"\n'
                   'B = 1  # run atom-restore send\n'
                   'C = f"{B} atom-restore"\n'
                   'D = ("atom-"\n'
                   '     "restore")\n'
                   'E = b"atom-restore"\n'
                   'def f():\n'
                   '    NAME = "atom-restore"\n')
        self.assertEqual(name_written(planted, "atom-restore"), [1, 2, 3, 4, 5, 7, 9])
        self.assertEqual(name_written('from smartsnap.cli import main\nNAME = "atom-restore"\n', "atom-restore"), [])

    def test_every_module_is_python_3_9(self):
        for name in modules():
            with open(os.path.join(PACKAGE, name + ".py"), encoding="utf-8") as fh:
                ast.parse(fh.read(), filename=name, feature_version=(3, 9))

    def test_modules_import_only_what_the_table_of_e10_allows(self):
        table = spec_module_table()
        self.assertEqual(sorted(table), sorted(set(modules()) - {"__init__", "__main__"}))
        for name, allowed in table.items():
            if allowed is not None:
                self.assertLessEqual(package_imports(name) - {"__init__"}, allowed, name)

    def test_external_commands_are_built_only_by_their_owner(self):
        owners = spec_command_owners()
        self.assertTrue(owners, "the table of command owners in E.10 was not found")
        for name in modules():
            for line, words in command_literals(name):
                for cmd, owner in owners.items():
                    if words[:len(cmd)] == cmd and name not in owner:
                        self.fail("%s.py:%d builds `%s`, which spec E.10 gives to %s"
                                  % (name, line, " ".join(cmd), ", ".join(sorted(owner))))

    def test_a_call_that_formats_deletes_or_moves_says_it_changes_the_system(self):
        """`mutating=True` written at the call itself (E.10): the runner skips such a command in a dry run (E.4). The
        steps of the restore run their apply only outside a dry run, so mutation testing cannot see this flag there;
        this check does (M7, 2026-11-24)."""
        changing = [("cryptsetup", "luksFormat"), ("cryptsetup", "luksKillSlot"), ("cryptsetup", "luksAddKey"),
                    ("mkfs.btrfs",), ("btrfs", "subvolume", "delete"), ("btrfs", "subvolume", "snapshot"),
                    ("rm",), ("mv", "-T")]
        found = 0
        for name in modules():
            with open(os.path.join(PACKAGE, name + ".py"), encoding="utf-8") as fh:
                tree = ast.parse(fh.read())
            for node in ast.walk(tree):
                if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "run"
                        and node.args and isinstance(node.args[0], ast.List)):
                    continue
                words = tuple(e.value for e in node.args[0].elts if isinstance(e, ast.Constant) and isinstance(e.value, str))
                if any(words[:len(c)] == c for c in changing):
                    found += 1
                    flag = next((k.value for k in node.keywords if k.arg == "mutating"), None)
                    self.assertTrue(isinstance(flag, ast.Constant) and flag.value is True,
                                    "%s.py:%d runs `%s` without mutating=True" % (name, node.lineno, " ".join(words[:3])))
        self.assertGreater(found, 10)

    def test_the_owner_check_finds_a_command_outside_its_owner(self):
        """The check above is not vacuous: every owner named does build its command."""
        for cmd, owner in spec_command_owners().items():
            for name in owner:
                built = {words for _, words in command_literals(name)}
                self.assertTrue(any(w[:len(cmd)] == cmd for w in built), (cmd, name))

    def test_the_rules_of_the_list_live_in_differences_only(self):
        """E.23, step 3 of M13: a table of paths that the restore treats apart is a rule of the list, in one place.
        A literal of three or more patterns of the rules outside `differences` is a second table."""
        from smartsnap import differences
        patterns = {p for rule in differences.PROGRAM_RULES for p in rule.patterns}
        found = []
        for name in modules():
            if name == "differences":
                continue
            with open(os.path.join(PACKAGE, name + ".py"), encoding="utf-8") as fh:
                tree = ast.parse(fh.read())
            for node in ast.walk(tree):
                if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
                    hits = [e.value for e in node.elts if isinstance(e, ast.Constant) and e.value in patterns]
                    if len(hits) >= 3:
                        found.append("%s:%d %s" % (name, node.lineno, hits))
        self.assertEqual(found, [])

    def test_every_module_has_its_test_file(self):
        """Spec E.15: the tests of `disk.py` are in `test_disk.py`, and nowhere else is searched."""
        untested = {"__init__", "__main__", "errors"}  # no logic of their own
        for name in sorted(set(modules()) - untested):
            self.assertTrue(os.path.exists(os.path.join(helpers.ROOT, "tests", "test_%s.py" % name)), name)

    def test_portable_modules_import_only_portable_modules(self):
        for name in sorted(PORTABLE):
            self.assertLessEqual(package_imports(name) - {"__init__"}, PORTABLE, name)

    def test_every_import_is_the_standard_library(self):
        """Spec 2.1, E.10: nothing to install; `__future__` is the language, not a package."""
        for name in modules():
            self.assertLessEqual(set(outside_imports(name)) - {"__future__"}, set(sys.stdlib_module_names), name)

    def test_every_runner_of_the_tests_is_the_real_runner(self):
        """Spec E.15: a test double replaces `_spawn` only, so it cannot drift from `Runner.run`."""
        tests = os.path.join(helpers.ROOT, "tests")
        for name in sorted(f for f in os.listdir(tests) if f.endswith(".py")):
            with open(os.path.join(tests, name), encoding="utf-8") as fh:
                tree = ast.parse(fh.read())
            for cls in (n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)):
                methods = {n.name: n for n in cls.body if isinstance(n, ast.FunctionDef)}
                if "_spawn" not in methods and "run" not in methods:
                    continue
                if not any(isinstance(n, ast.Name) and n.id == "argv" for m in methods.values() for n in ast.walk(m)) \
                        and not any(a.arg == "argv" for m in methods.values() for a in m.args.args):
                    continue  # a `run` that has nothing to do with commands (TestCase.run)
                bases = [ast.unparse(b) for b in cls.bases]
                self.assertTrue([b for b in bases if b.endswith("Runner")], "%s: %s must inherit Runner" % (name, cls.name))
                if "run" in methods:  # only to record the call, passing everything on
                    self.assertIsNotNone(methods["run"].args.kwarg, "%s: %s.run must take **kwargs" % (name, cls.name))
                    self.assertEqual([a.arg for a in methods["run"].args.args], ["self", "argv"])


# What reads outside data (M10, ADR-0011): a function with one of these names, or one that calls one of these.
READER_NAMES = ("parse_", "read_", "_parse", "_read", "load")
READER_CALLS = {("json", "loads"), ("json", "load"), ("tarfile", "open"), ("tomllib", "loads"), ("tomllib", "load"),
                ("configparser", "ConfigParser")}


def readers():
    """{"module.function" or "module.Class.method"} of every reader of outside data in the package."""
    found = set()
    for name in modules():
        with open(os.path.join(PACKAGE, name + ".py"), encoding="utf-8") as fh:
            tree = ast.parse(fh.read())

        def visit(body, prefix):
            for node in body:
                if isinstance(node, ast.ClassDef):
                    visit(node.body, prefix + node.name + ".")
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    calls = {(c.func.value.id, c.func.attr) for c in ast.walk(node) if isinstance(c, ast.Call)
                             and isinstance(c.func, ast.Attribute) and isinstance(c.func.value, ast.Name)}
                    if node.name.startswith(READER_NAMES) or calls & READER_CALLS:
                        found.add(prefix + node.name)
        visit(tree.body, name + ".")
    return found


WHY = ("core", "supporting", "generic")
HOW = ("dependency", "prior art", "own")
OWN = ("searched", "needs its own")
SOURCES = os.path.join(helpers.SPEC_DIR, "data", "sources.json")


def read_sources(path=SOURCES):
    """{module: entry} of `spec/data/sources.json` (spec E.10, M17)."""
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)["modules"]


def source_problems(entries, module_names, user_decisions):
    """What makes the sources fail (ADR-0074, ADR-0075, ADR-0076): a module without an entry or an entry of no
    module, a value outside its list, a `core` that names no decision of the user, an entry without parts, an empty
    part or source, an `own` part that says neither that it was searched nor why it needs its own."""
    problems = ["%s: no source" % m for m in sorted(set(module_names) - set(entries))]
    for module, entry in sorted(entries.items()):
        if module not in module_names:
            problems.append("%s: not a module" % module)
        why, decisions = entry.get("why"), entry.get("decisions", [])
        if why not in WHY:
            problems.append("%s: why is %r" % (module, why))
        if why == "core" and not set(decisions) & user_decisions:
            problems.append("%s: core names no decision of the user" % module)
        if why != "core" and decisions:
            problems.append("%s: decisions without core" % module)
        if not entry.get("parts"):
            problems.append("%s: no parts" % module)
        for part in entry.get("parts", []):
            where = "%s, %s" % (module, part.get("part") or "(no part)")
            if part.get("how") not in HOW:
                problems.append("%s: how is %r" % (where, part.get("how")))
            if not part.get("part") or not part.get("source"):
                problems.append("%s: an empty part or source" % where)
            if part.get("how") == "own" and part.get("own") not in OWN:
                problems.append("%s: own without what was searched or why it needs its own" % where)
            if "candidate" in part and not part["candidate"]:
                problems.append("%s: an empty candidate" % where)
    return problems


def user_decisions():
    """The D of section 1 and the accepted records decided by the user: what a `core` source may name."""
    found = set(re.findall(r"^\| (D\d+) \|", helpers.spec_section("## 1."), re.M))
    sys.path.insert(0, os.path.join(helpers.ROOT, "tools"))
    import decisions
    for meta, _title, _body in decisions.read_records().values():
        if meta["status"] == "accepted" and "user" in meta.get("decision-makers", []):
            found.add(meta["id"])
    return found


class SourcesOfModules(helpers.TestCase):
    """M17 (ADR-0076): every module says where it comes from, and no value is empty. An atomic, triggered fitness
    function (ADR-0075): it checks that the values are there and well formed, not whether they are right."""

    def test_every_module_has_its_source(self):
        names = set(modules()) - {"__init__", "__main__"}
        self.assertEqual(source_problems(read_sources(), names, user_decisions()), [])

    def test_the_check_finds_each_kind_of_problem(self):
        def entry(why="core", decisions=("D9",), **part):
            p = {"part": "p", "how": "own", "own": "needs its own", "source": "D9"}
            p.update(part)
            return {"why": why, "decisions": list(decisions), "parts": [p]}
        self.assertEqual(source_problems({"a": entry()}, {"a"}, {"D9"}), [])
        cases = [
            ({"a": entry(), "b": entry()}, "b: not a module"),
            ({"a": entry(why="useful")}, "why is 'useful'"),
            ({"a": entry(decisions=("D4",))}, "core names no decision"),
            ({"a": entry(why="supporting")}, "decisions without core"),
            ({"a": dict(entry(), parts=[])}, "no parts"),
            ({"a": entry(how="built")}, "how is 'built'"),
            ({"a": entry(part="")}, "an empty part or source"),
            ({"a": entry(source="")}, "an empty part or source"),
            ({"a": entry(own="by hand")}, "own without"),
            ({"a": entry(candidate="")}, "an empty candidate"),
        ]
        for entries, problem in cases:
            with self.subTest(problem=problem):
                found = source_problems(entries, {"a"}, {"D9"})
                self.assertTrue(any(problem in p for p in found), found)
        self.assertEqual(source_problems({"a": entry()}, {"a", "c"}, {"D9"}), ["c: no source"])

    def test_the_file_is_written_as_the_rule_of_formats_says(self):
        """ADR-0079: indented, keys sorted, so that a change is a diff of its own lines."""
        with open(SOURCES, encoding="utf-8") as fh:
            text = fh.read()
        self.assertEqual(text, json.dumps(json.loads(text), indent=1, sort_keys=True, ensure_ascii=False) + "\n")

    def test_every_decision_of_section_1_has_its_source(self):
        """M17 step 4: the D of section 1 and the older decisions of the plan, which are not records (ADR-0077)."""
        with open(SOURCES, encoding="utf-8") as fh:
            entries = json.load(fh)["decisions"]
        self.assertEqual(decision_problems(entries, user_decisions()), [])

    def test_the_check_of_decisions_finds_each_kind_of_problem(self):
        def entry(**values):
            e = {"id": "D9", "title": "t", "why": "core", "how": "own", "own": "needs its own", "source": "s"}
            e.update(values)
            return e
        self.assertEqual(decision_problems([entry()], {"D9"}), [])
        cases = [
            ([], "D9: no source"),
            ([entry(why="useful")], "why is 'useful'"),
            ([entry(how="built")], "how is 'built'"),
            ([entry(source="")], "an empty title or source"),
            ([entry(own="by hand")], "own without"),
            ([entry(candidate="")], "an empty candidate"),
        ]
        for entries, problem in cases:
            with self.subTest(problem=problem):
                found = decision_problems(entries, {"D9"})
                self.assertTrue(any(problem in p for p in found), found)


def decision_problems(entries, user_decisions):
    """What makes the sources of the decisions fail: a D of section 1 without an entry, a value outside its list, an
    empty title or source, an `own` that says neither that it was searched nor why it needs its own."""
    ds = {d for d in user_decisions if re.fullmatch(r"D\d+", d)}
    problems = ["%s: no source" % d for d in sorted(ds - {e.get("id") for e in entries})]
    for e in entries:
        where = "%s, %s" % (e.get("id"), e.get("title"))
        if e.get("why") not in WHY:
            problems.append("%s: why is %r" % (where, e.get("why")))
        if e.get("how") not in HOW:
            problems.append("%s: how is %r" % (where, e.get("how")))
        if not e.get("title") or not e.get("source"):
            problems.append("%s: an empty title or source" % where)
        if e.get("how") == "own" and e.get("own") not in OWN:
            problems.append("%s: own without what was searched or why it needs its own" % where)
        if "candidate" in e and not e["candidate"]:
            problems.append("%s: an empty candidate" % where)
    return problems


class FuzzedReaders(helpers.TestCase):
    """Every reader of outside data is a row of the fuzzer or an exemption with its reason (E.15, ADR-0011), and the
    test file of every module with rows runs them. A list kept complete only by care went incomplete once."""

    def test_every_reader_has_a_row_or_a_reason(self):
        import fuzz
        rows = {"%s.%s" % (module, name) for name, (module, *_rest) in fuzz.targets().items()}
        self.assertEqual(sorted(readers() - rows - set(fuzz.EXEMPT)), [], "readers with neither a row nor a reason")
        self.assertEqual(sorted((rows | set(fuzz.EXEMPT)) - readers()), [], "rows or reasons for no reader")
        self.assertEqual(sorted(rows & set(fuzz.EXEMPT)), [])

    def test_the_test_file_of_every_module_with_rows_runs_them(self):
        import fuzz
        for module in sorted({m for m, *_rest in fuzz.targets().values()}):
            with open(os.path.join(helpers.ROOT, "tests", "test_%s.py" % module), encoding="utf-8") as fh:
                self.assertIn('module = "%s"' % module, fh.read(), "test_%s.py has no FuzzTests" % module)

    def test_the_finder_sees_a_reader_by_its_name_and_by_its_call(self):
        found = readers()
        self.assertTrue({"parsers.parse_fstab", "state.load_state", "progress.Progress.load",
                         "restore_etc.read_tar", "snapshots.images"} <= found, found)
        self.assertNotIn("parsers.unescape_mountinfo", found)


# --- the owners of the policies (spec/data/policies.json, ADR-0084) -------------------------------------------

def policies():
    with open(os.path.join(helpers.SPEC_DIR, "data", "policies.json"), encoding="utf-8") as fh:
        return json.load(fh)


def uses(source, policy):
    """[(line, what)] of every use in `source` of what the policy is about: an import of a module, a reference to a
    function of the standard library (also imported by its name, and `.unlink`/`.rmdir` of any object, as of a Path),
    or a string that is not a docstring and holds the word."""
    tree, what, found = ast.parse(source), policy["what"], []
    docstrings = {id(n.body[0].value) for n in ast.walk(tree)
                  if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and n.body
                  and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
    for n in ast.walk(tree):
        if policy["kind"] == "import" and isinstance(n, (ast.Import, ast.ImportFrom)):
            names = [n.module or ""] if isinstance(n, ast.ImportFrom) else [a.name for a in n.names]
            found += [(n.lineno, x) for x in names if x.split(".")[0] in what]
        elif policy["kind"] == "method" and isinstance(n, ast.Attribute) and n.attr in what:
            found.append((n.lineno, n.attr))
        elif policy["kind"] == "call" and isinstance(n, ast.Attribute):
            name = "%s.%s" % (n.value.id, n.attr) if isinstance(n.value, ast.Name) else n.attr
            if name in what or n.attr in ("unlink", "rmdir"):
                found.append((n.lineno, name))
        elif policy["kind"] == "call" and isinstance(n, ast.ImportFrom):
            found += [(n.lineno, x) for x in ("%s.%s" % (n.module, a.name) for a in n.names) if x in what]
        elif policy["kind"] == "string" and isinstance(n, ast.Constant) and isinstance(n.value, str) \
                and id(n) not in docstrings and any(w in n.value.lower() for w in what):
            found.append((n.lineno, n.value))
    return found


def source_of(name):
    with open(os.path.join(PACKAGE, name + ".py"), encoding="utf-8") as fh:
        return fh.read()


class Policies(helpers.TestCase):
    def test_each_policy_is_kept_outside_its_owners_and_exceptions(self):
        found = []
        for policy in policies()["policies"]:
            allowed = {(e["module"], e["text"]) for e in policy.get("exceptions", [])}
            for name in modules():
                if name not in policy["owners"]:
                    found += ["%s: %s.py:%d %r (%s)" % (policy["id"], name, line, what[:80], policy["policy"])
                              for line, what in uses(source_of(name), policy) if (name, what) not in allowed]
        self.assertEqual(found, [])

    def test_no_owner_and_no_exception_is_left_over(self):
        for policy in policies()["policies"]:
            for name in policy["owners"]:
                self.assertTrue(uses(source_of(name), policy), (policy["id"], name))
            for e in policy.get("exceptions", []):
                self.assertIn(e["text"], [w for _, w in uses(source_of(e["module"]), policy)], (policy["id"], e["module"]))

    def test_every_policy_owner_and_exception_says_why(self):
        for policy in policies()["policies"]:
            self.assertTrue(policy["policy"] and policy["decided_by"] and all(policy["owners"].values()), policy["id"])
            for e in policy.get("exceptions", []):
                self.assertTrue(e["reason"] and e["decided_by"], (policy["id"], e))

    def test_a_planted_use_is_found(self):
        by_id = {p["id"]: p for p in policies()["policies"]}
        planted = ('"""bazzite in a docstring"""\n'
                   'import subprocess\n'
                   'from shutil import rmtree\n'
                   'os.remove(x)\n'
                   'path.unlink()\n'
                   'A = "Bazzite only"\n'
                   'now().strftime("%Y")\n')
        self.assertEqual([line for line, _ in uses(planted, by_id["processes"])], [2])
        self.assertEqual(sorted(line for line, _ in uses(planted, by_id["deletes"])), [3, 4, 5])
        self.assertEqual([line for line, _ in uses(planted, by_id["bazzite"])], [6])
        self.assertEqual([line for line, _ in uses(planted, by_id["time"])], [7])


def builds(name, command):
    """Whether the module builds `command`; the last word may follow other arguments (`tar -x` does)."""
    return any(words[:len(command)] == tuple(command) for _, words in command_literals(name))


def unchecked_writes(source):
    """The lines of `run(..., mutating=True, check=False)`: a write whose failure the runner does not tell."""
    def flag(call, name):
        return next((k.value.value for k in call.keywords if k.arg == name and isinstance(k.value, ast.Constant)), None)
    return [n.lineno for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Call) and flag(n, "mutating") is True
            and flag(n, "check") is False]


class BigWrites(helpers.TestCase):
    """ADR-0138: every command that writes much has a row that says how a full disk is told, and no write goes by
    without it."""

    def test_a_big_write_is_built_only_where_the_table_names_it(self):
        for row in policies()["big_writes"]:
            built = {name for name in modules() if builds(name, row["command"])}
            self.assertEqual(built, set(row["modules"]), row["command"])

    def test_a_write_the_runner_does_not_tell_of_says_it_itself(self):
        noted = {name for name in modules() if "full_disk_note(" in source_of(name)}
        told = {name for row in policies()["big_writes"] if row["told"] == "note" for name in row["modules"]}
        unchecked = {name for name in modules() if name != "runner" and unchecked_writes(source_of(name))}
        exempt = set(policies()["unchecked_writes"])
        self.assertLessEqual(told, noted)
        self.assertLessEqual(unchecked - exempt, noted)
        self.assertLessEqual(exempt, unchecked)

    def test_a_planted_unchecked_write_is_found(self):
        self.assertEqual(unchecked_writes('r.run(["cp"], mutating=True, check=False)\nr.run(["x"], check=False)\n'), [1])


def unflagged_runs(source):
    """(line, argv) of every `run` or `pipe` of the runner that does not write `mutating=True`: it runs in a dry run
    too."""
    for n in ast.walk(ast.parse(source)):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("run", "pipe") \
                and ast.unparse(n.func.value).split(".")[-1] in ("runner", "r"):
            flag = next((k.value for k in n.keywords if k.arg == "mutating"), None)
            if not (isinstance(flag, ast.Constant) and flag.value is True):
                yield n.lineno, n.args[0]


def reads_only(node, reading):
    """Whether the argv written out at the call begins with a command of the list; an entry that ends in `$` allows
    no argument after it."""
    if not isinstance(node, ast.List):
        return False
    words = []
    for elt in node.elts:
        if not (isinstance(elt, ast.Constant) and isinstance(elt.value, str)):
            break
        words.append(elt.value)
    for entry in reading:
        command = entry.rstrip("$").split()
        if words[:len(command)] == command and not (entry.endswith("$") and len(node.elts) > len(command)):
            return True
    return False


class DryRun(helpers.TestCase):
    """E.4: what runs in a dry run reads only. The list is of what may run, so a new command is refused until it is
    shown to read (ADR-0139)."""

    def test_a_call_that_runs_in_a_dry_run_only_reads(self):
        reading = policies()["reading_commands"]
        computed = {(e["module"], e["argv"]) for e in policies()["computed_commands"]}
        seen, found = set(), []
        for name in modules():
            for line, argv in unflagged_runs(source_of(name)):
                if reads_only(argv, reading):
                    continue
                key = (name, ast.unparse(argv))
                seen.add(key)
                if key not in computed:
                    found.append("%s.py:%d %s" % (name, line, key[1]))
        self.assertEqual(found, [])
        self.assertEqual(computed - seen, set(), "an exception that no call needs")

    def test_a_planted_change_without_the_flag_is_found(self):
        planted = 'ctx.runner.run(["cp", "-a", a, b])\nr.run(["rpm-ostree", "kargs", "--append=x"])\n'
        found = [line for line, argv in unflagged_runs(planted) if not reads_only(argv, ["rpm-ostree kargs$"])]
        self.assertEqual(found, [1, 2])


class BuildTests(helpers.TestCase):
    def test_the_stamp_names_the_commit_and_says_when_the_sources_differ_from_it(self):
        """ADR-0143: none outside a work tree; the label is `commit, date`, with `+changes` for a changed tree."""
        import build
        from smartsnap import build_label
        with tempfile.TemporaryDirectory() as tree:
            self.assertIsNone(build.stamp(tree))
            os.makedirs(os.path.join(tree, "src"))
            os.makedirs(os.path.join(tree, "tools"))
            env = dict(os.environ, GIT_AUTHOR_DATE="2026-12-14T10:00:00 +0000",
                       GIT_COMMITTER_DATE="2026-12-14T10:00:00 +0000")
            for argv in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@example.invalid",
                                                          "commit", "-q", "--allow-empty", "-m", "c"]):
                subprocess.run(["git", "-C", tree] + argv, check=True, env=env, capture_output=True)
            self.assertRegex(build_label(build.stamp(tree)), r"^[0-9a-f]{7,}, 2026-12-14$")
            with open(os.path.join(tree, "src", "x.py"), "w") as fh:
                fh.write("")
            self.assertRegex(build_label(build.stamp(tree)), r"^[0-9a-f]{7,}\+changes, 2026-12-14$")
        for broken in (None, b"", b"[]", b"{}"):
            self.assertEqual(build_label(broken), "build unknown", broken)

    def test_zipapp_runs_and_is_reproducible(self):
        sys.path.insert(0, os.path.join(helpers.ROOT, "tools"))
        try:
            import build
        finally:
            sys.path.pop(0)
        with tempfile.TemporaryDirectory() as tmp:
            a, b = os.path.join(tmp, "a"), os.path.join(tmp, "b")
            build.build(a)
            build.build(b)
            with open(a, "rb") as fa, open(b, "rb") as fb:
                self.assertEqual(fa.read(), fb.read())
            self.assertTrue(os.access(a, os.X_OK))
            out = subprocess.run([sys.executable, a, "--version"], capture_output=True, text=True, check=True)
            # the version, then the commit of the sources and its date (ADR-0143)
            self.assertRegex(out.stdout.strip(), r"^atom-restore %s \([0-9a-f]{7,}(\+changes)?, \d{4}-\d\d-\d\d\)$"
                             % re.escape(__version__))


if __name__ == "__main__":
    unittest.main()
