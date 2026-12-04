"""tools/lint.sh and its settings in pyproject.toml (spec E.15): every script of the project is under the linter of
its language (ADR-0021). The linters themselves run in the hook, not here."""
import glob
import os
import re
import subprocess

import helpers

try:
    import tomllib
except ImportError:  # Python < 3.11
    tomllib = None


def project_files():
    """The files git tracks, or None without git."""
    try:
        out = subprocess.run(["git", "-C", helpers.ROOT, "ls-files"], capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    return [p for p in out.splitlines() if os.path.isfile(os.path.join(helpers.ROOT, p))]


def interpreter(path):
    """"python", "shell" or None, by the extension or the first line."""
    if path.endswith(".py"):
        return "python"
    if path.endswith(".sh"):
        return "shell"
    try:
        with open(os.path.join(helpers.ROOT, path), "rb") as fh:
            first = fh.readline(200)
    except OSError:
        return None
    if first.startswith(b"#!"):
        if b"python" in first:
            return "python"
        if re.search(rb"\b(ba)?sh\b", first):
            return "shell"
    return None


def glob_regex(pattern):
    """A ruff `include` pattern as a regex: `**/` is any number of directories, `*` stays inside one."""
    out = ""
    for part in re.split(r"(\*\*/|\*)", pattern):
        out += {"**/": "(?:.*/)?", "*": "[^/]*"}.get(part, re.escape(part))
    return re.compile(out + r"\Z")


def shellcheck_globs():
    with open(os.path.join(helpers.ROOT, "tools", "lint.sh"), encoding="utf-8") as fh:
        line = next(line for line in fh if '"$bin/shellcheck"' in line)
    return line.split('"$bin/shellcheck"', 1)[1].split("||")[0].split()


class EveryScriptIsLinted(helpers.TestCase):
    def setUp(self):
        self.files = project_files()
        if self.files is None:
            self.skipTest("no git to list the files of the project")

    def test_every_python_file_is_in_the_include_of_ruff(self):
        if tomllib is None:
            self.skipTest("tomllib needs Python 3.11")
        with open(os.path.join(helpers.ROOT, "pyproject.toml"), "rb") as fh:
            include = [glob_regex(p) for p in tomllib.load(fh)["tool"]["ruff"]["include"]]
        python = [p for p in self.files if interpreter(p) == "python"]
        self.assertIn("atom-restore", python)
        self.assertEqual([p for p in python if not any(r.match(p) for r in include)], [])

    def test_every_shell_script_is_given_to_shellcheck(self):
        checked = {os.path.relpath(p, helpers.ROOT) for g in shellcheck_globs() for p in glob.glob(os.path.join(helpers.ROOT, g))}
        shell = [p for p in self.files if interpreter(p) == "shell"]
        self.assertIn("tools/hooks/pre-commit", shell)
        self.assertEqual([p for p in shell if p not in checked], [])

    def test_the_patterns_mean_what_ruff_means(self):
        self.assertTrue(glob_regex("tests/**/*.py").match("tests/test_x.py"))
        self.assertTrue(glob_regex("tests/**/*.py").match("tests/prop/test_x.py"))
        self.assertFalse(glob_regex("tools/*.py").match("tools/vm/x.py"))
