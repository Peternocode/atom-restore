"""Rules of the code layout that spec E.10 states and that nothing else would notice being broken."""
import ast
import inspect
import os
import subprocess
import sys
import tempfile
import unittest

import helpers
from smartsnap import __version__, runner

PACKAGE = os.path.join(helpers.SRC, "smartsnap")
# Spec D8: what `list` and `restore path` are built from must run on any Linux with Python 3.9.
PORTABLE = {"errors", "runner", "parsers"}


def modules():
    return sorted(f[:-3] for f in os.listdir(PACKAGE) if f.endswith(".py"))


def package_imports(name):
    with open(os.path.join(PACKAGE, name + ".py"), encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.level == 1:
                found.update([node.module] if node.module else [a.name for a in node.names])
            elif node.module and node.module.split(".")[0] == "smartsnap":
                found.add(node.module.split(".", 1)[1] if "." in node.module else "__init__")
    return found


class LayoutTests(unittest.TestCase):
    def test_every_module_is_python_3_9(self):
        for name in modules():
            with open(os.path.join(PACKAGE, name + ".py"), encoding="utf-8") as fh:
                ast.parse(fh.read(), filename=name, feature_version=(3, 9))

    def test_portable_modules_import_only_portable_modules(self):
        for name in sorted(PORTABLE):
            self.assertLessEqual(package_imports(name), PORTABLE, name)

    def test_fake_runner_has_the_signature_of_the_runner(self):
        def shape(fn):
            return [(p.name, p.kind, p.default) for p in inspect.signature(fn).parameters.values()]
        self.assertEqual(shape(helpers.FakeRunner.run), shape(runner.Runner.run))


class BuildTests(unittest.TestCase):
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
            self.assertEqual(out.stdout.strip(), "smartsnap " + __version__)


if __name__ == "__main__":
    unittest.main()
