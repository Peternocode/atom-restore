#!/usr/bin/env python3
"""Measure the unit tests (spec E.15). Development only, report only: nothing here fails a build or is needed to
build or run smartsnap (`fuzz` exits 1 when it finds a crash, so that a long run can be scripted).

    tools/measure.py coverage              branch coverage of src/smartsnap by the unit tests
    tools/measure.py mutants [NAME...]     mutation testing of the modules in [tool.mutmut] of pyproject.toml,
                                           or only the mutants NAME (`smartsnap.target*`), then the report
    tools/measure.py report                the report of the last mutation run, without running anything
    tools/measure.py fuzz [CASES [SEED]]   every reader of outside data (tests/fuzz.py) on CASES broken inputs
                                           each (default 20000), from SEED (default: a new one, printed)

The tools live in the virtual environment of tools/lint.sh (default ~/.venvs/smartsnap-dev; set
SMARTSNAP_DEV_VENV to change it), with these three more:
    ~/.venvs/smartsnap-dev/bin/pip install coverage mutmut pytest

A mutant is a small change of the code (`>` for `>=`, a call removed, a string changed); a mutant that no test
notices "survived". A survivor that changes only what a message says (its text or what it shows, inside a `raise`,
a `print`, a prompt or a call of the logger) is counted apart as "message": E.15 asserts the wording of a message
only where it is the instruction to the person, and such an instruction is asserted, so its mutants are killed.
Every other survivor is listed with its change, for a test to be written or for the reason it cannot matter to be
noted. The full list is in build/mutants-report.txt.
"""
import ast
import collections
import difflib
import io
import os
import re
import subprocess
import sys
import tokenize

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VENV = os.environ.get("SMARTSNAP_DEV_VENV") or os.path.expanduser("~/.venvs/smartsnap-dev")
REPORT = os.path.join(ROOT, "build", "mutants-report.txt")
SHOWN = 40  # survivors printed in full; the rest are in REPORT


def tool(name):
    path = os.path.join(VENV, "bin", name)
    if not os.access(path, os.X_OK):
        sys.exit("measure: %s is not installed in %s (see the header of this script)" % (name, VENV))
    return path


def run(argv, **kwargs):
    return subprocess.run(argv, cwd=ROOT, check=False, **kwargs)


def coverage():
    cov = tool("coverage")
    tests = run([cov, "run", "-m", "unittest", "discover", "-s", "tests"], stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE, text=True)
    if tests.returncode != 0:
        sys.exit("measure: the unit tests fail; fix them first\n" + tests.stderr[-2000:])
    return run([cov, "report"]).returncode


def skeleton(code):
    """The tokens of the code with every string replaced by a placeholder, and the strings themselves."""
    tokens, strings = [], []
    try:
        for tok in tokenize.generate_tokens(io.StringIO(code).readline):
            if tok.type == tokenize.STRING:
                tokens.append("S")
                strings.append(tok.string)
            elif tok.type not in (tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT,
                                  tokenize.COMMENT, tokenize.ENDMARKER):
                tokens.append(tok.string)
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return None, None
    return tokens, strings


def changed_lines(diff):
    old = [line[1:] for line in diff.splitlines() if line.startswith("-") and not line.startswith("---")]
    new = [line[1:] for line in diff.splitlines() if line.startswith("+") and not line.startswith("+++")]
    return "\n".join(old), "\n".join(new)


def wording_only(diff):
    """True when the mutant changes nothing but text: the code is the same token for token, and every string it
    changed is prose (it has a space), not a word of a command line such as `--key-slot`."""
    old, new = changed_lines(diff)
    old_tokens, old_strings = skeleton(old.strip())
    new_tokens, new_strings = skeleton(new.strip())
    if old_tokens is None or new_tokens is None or old_tokens != new_tokens:
        return False
    return all(" " in a for a, b in zip(old_strings, new_strings) if a != b)


def split_name(name):
    """(module, function) of a mutant: `smartsnap.target.x_check_marker__mutmut_3`, or for a method
    `smartsnap.progress.x\u01c1Progress\u01c1record__mutmut_2`."""
    m = re.match(r"(.+?)\.x[_\u01c1](.+?)__mutmut_\d+$", name)
    return m.group(1), m.group(2).split("\u01c1")[-1]


LOGGER_CALLS = {"debug", "info", "warning", "error", "exception", "critical"}
_trees = {}


def _is_message(node):
    if isinstance(node, ast.Raise):
        return True
    if isinstance(node, ast.Call):
        f = node.func
        return ((isinstance(f, ast.Name) and f.id in ("print", "input"))
                or (isinstance(f, ast.Attribute) and (f.attr in LOGGER_CALLS or f.attr == "getpass")))
    return False


def inside_message(name, diff):
    """True when every changed line of the mutant lies inside a message: a `raise`, a `print` or a logger call of the
    function that `name` (`smartsnap.target.x_check_marker__mutmut_3`) mutates."""
    module, function = split_name(name)
    path = os.path.join(ROOT, "src", *module.split(".")) + ".py"
    if path not in _trees:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        _trees[path] = (ast.parse(text), text.splitlines())
    tree, lines = _trees[path]
    funcs = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == function]
    old, _ = changed_lines(diff)
    if not funcs or not old.strip():
        return False
    messages = [n for f in funcs for n in ast.walk(f) if _is_message(n)]
    for line in old.splitlines():
        numbers = [i + 1 for f in funcs for i in range(f.lineno - 1, f.end_lineno) if lines[i].strip() == line.strip()]
        if not numbers or not any(m.lineno <= n <= m.end_lineno for n in numbers for m in messages):
            return False
    return True


_mutated = {}


def mutant_diff(name, status):
    """The change of one mutant as a unified diff, read from the mutated copy in mutants/ (where mutmut keeps every
    mutant beside the original function), as `mutmut show` prints it but without starting it once per mutant."""
    module, _ = split_name(name)
    path = os.path.join(ROOT, "mutants", "src", *module.split(".")) + ".py"
    if path not in _mutated:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        lines = text.splitlines()
        _mutated[path] = {n.name: lines[n.lineno - 1:n.end_lineno] for n in ast.walk(ast.parse(text))
                          if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and "__mutmut_" in n.name}
    funcs = _mutated[path]
    local = name[len(module) + 1:]
    original = funcs.get(re.sub(r"__mutmut_\d+$", "__mutmut_orig", local), [])
    mutated = [line.replace(local, re.sub(r"__mutmut_\d+$", "__mutmut_orig", local)) for line in funcs.get(local, [])]
    file = "src/%s.py" % module.replace(".", "/")
    body = difflib.unified_diff(original, mutated, file, file, n=1, lineterm="")
    return "# %s: %s\n%s\n" % (name, status, "\n".join(body))


def results():
    """{mutant name: status} of the last run."""
    out = run([tool("mutmut"), "results", "--all", "true"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
              text=True).stdout
    return dict(re.findall(r"^\s*(\S+): (.+)$", out, re.M))


def report():
    statuses = results()
    if not statuses:
        sys.exit("measure: no mutation run found (tools/measure.py mutants)")
    counts = collections.defaultdict(collections.Counter)
    logic = []
    for name, status in sorted(statuses.items()):
        module = split_name(name)[0]
        if status == "not checked":
            continue
        if status == "survived":
            diff = mutant_diff(name, status)
            if wording_only(diff) or inside_message(name, diff):
                status = "survived: message"
            else:
                status = "survived: logic"
                logic.append((name, diff))
        counts[module][status] += 1
    columns = ("killed", "survived: logic", "survived: message")
    others = sorted({s for c in counts.values() for s in c} - set(columns))
    lines = ["%-28s %8s %8s %8s  %s" % ("module", "killed", "logic", "message", "other")]
    for module, c in sorted(counts.items()):
        rest = ", ".join("%s %d" % (s, c[s]) for s in others if c[s])
        lines.append("%-28s %8d %8d %8d  %s" % (module, c["killed"], c["survived: logic"], c["survived: message"], rest))
    total = collections.Counter()
    for c in counts.values():
        total.update(c)
    checked = sum(total.values())
    lines.append("%-28s %8d %8d %8d  of %d checked; killed or message: %.0f%%"
                 % ("total", total["killed"], total["survived: logic"], total["survived: message"], checked,
                    100.0 * (total["killed"] + total["survived: message"]) / max(checked, 1)))
    full = lines + ["", "Survivors that change the logic:"] + [d.rstrip() for _, d in logic]
    os.makedirs(os.path.dirname(REPORT), exist_ok=True)
    with open(REPORT, "w", encoding="utf-8") as fh:
        fh.write("\n".join(full) + "\n")
    print("\n".join(lines))
    if logic:
        print("\nSurvivors that change the logic (%d; the first %d, all in %s):" % (len(logic), min(SHOWN, len(logic)),
                                                                              os.path.relpath(REPORT, ROOT)))
        for _, diff in logic[:SHOWN]:
            print(diff.rstrip())
    return 0


def mutants(names):
    code = run([tool("mutmut"), "run", "--max-children", str(max(1, (os.cpu_count() or 2) - 1))] + names,
               stdout=subprocess.DEVNULL).returncode
    if code != 0:
        sys.exit("measure: mutmut stopped with %d; `mutants/mutmut-debug.log` and a run of mutmut by hand say why"
                 % code)
    return report()


def fuzz(argv):
    """Standard library only: runs here, without the virtual environment."""
    import random
    sys.path[:0] = [os.path.join(ROOT, "tests"), os.path.join(ROOT, "src")]
    import fuzz as fuzzer
    cases = int(argv[0]) if argv else 20000
    seed = int(argv[1]) if len(argv) > 1 else random.SystemRandom().randrange(1 << 31)
    print("fuzz: %d cases per reader, seed %d (`tools/measure.py fuzz %d %d` repeats it)" % (cases, seed, cases, seed))
    crashed = 0
    for name, (_, parse, seeds, allowed) in sorted(fuzzer.targets().items()):
        found = fuzzer.failures(parse, seeds, cases, seed, allowed)
        crashed += bool(found)
        print("%-26s %s" % (name, "%d crashes" % len(found) if found else "ok"))
        for text, exc in found[:3]:
            print("    %r\n      -> %s: %s" % (text[:300], type(exc).__name__, exc))
    return 1 if crashed else 0


def main(argv):
    if argv[:1] == ["coverage"] and len(argv) == 1:
        return coverage()
    if argv[:1] == ["mutants"]:
        return mutants(argv[1:])
    if argv == ["report"]:
        return report()
    if argv[:1] == ["fuzz"] and len(argv) <= 3:
        return fuzz(argv[1:])
    print(__doc__.split("\n\n")[1], file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
