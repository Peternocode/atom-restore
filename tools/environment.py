#!/usr/bin/env python3
"""What the program needs of a system, derived, against what each system has, recorded (spec E.5, ADR-0091).

    python3 tools/environment.py needs            # the commands the code runs, the interpreters of the carried files
    python3 tools/environment.py record NAME      # boot the VM base NAME (E.19) and record what it has

The needs are not written by hand: the commands are read from the code (the argv given to `Runner.run` and
`Runner.pipe`, followed through names, loops, helpers and the functions that build them), and the interpreters
from the first line of each file the program puts beside itself (itself and btrbk). A command the reading cannot
follow is a site of its own in `unresolved`, and the test of the environment fails on it: a command must be
readable from the code. The record of a system is `tests/fixtures/environment-<name>.json`.
"""
import ast
import datetime
import importlib
import json
import os
import shlex
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKAGE = os.path.join(ROOT, "src", "smartsnap")
FIXTURES = os.path.join(ROOT, "tests", "fixtures")
RUN_METHODS = {"run": 1, "pipe": 2}  # the methods of the runner and how many of their first arguments are argv
NOT_THE_PROGRAM = {"runner"}         # the runner passes on what it is given


def _modules(package):
    return sorted(f[:-3] for f in os.listdir(package) if f.endswith(".py"))


class _Module:
    """One module, parsed, with what the resolver needs: its functions, its module-level assignments, its imports."""

    def __init__(self, package, name):
        self.name = name
        with open(os.path.join(package, name + ".py"), encoding="utf-8") as fh:
            self.tree = ast.parse(fh.read())
        self.functions = {n.name: n for n in ast.walk(self.tree) if isinstance(n, ast.FunctionDef)}
        self.constants = {}
        for node in self.tree.body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                self.constants[node.targets[0].id] = node.value
        self.imported = {}
        for node in self.tree.body:
            if isinstance(node, ast.ImportFrom) and node.level == 1 and node.module:
                for alias in node.names:
                    self.imported[alias.asname or alias.name] = node.module


FAILURES = {"Failure", "SmartsnapError", "OSError", "FileNotFoundError", "Exception"}


def _tolerated(tree):
    """The ids of the calls inside a `try` that catches the failure of a command that is not there and does not
    raise it on: the program goes on without the command (`snapper_problem`: "snapper is not installed")."""
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Try):
            caught = set()
            for handler in node.handlers:
                if any(isinstance(n, ast.Raise) for n in ast.walk(handler)):
                    continue  # it names the failure and raises it on: the command is needed
                types = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
                caught.update(t.id if isinstance(t, ast.Name) else getattr(t, "attr", None) for t in types if t)
            if caught & FAILURES:
                out.update(id(n) for stmt in node.body for n in ast.walk(stmt))
    return out


class Resolver:
    """The first word of every command the program runs, by module."""

    def __init__(self, package=PACKAGE):
        sys.path.insert(0, os.path.join(ROOT, "src"))
        self.modules = {name: _Module(package, name) for name in _modules(package)}
        self.needs = {}        # {first word: {modules}}
        self.required = set()  # the first words of a call that is not inside a try that catches its failure
        self.unresolved = []   # ["module:line expression"]

    def run(self):
        for name, mod in self.modules.items():
            if name in NOT_THE_PROGRAM:
                continue
            tolerated = _tolerated(mod.tree)
            for scope in [mod.tree] + list(mod.functions.values()):
                for call in self._calls(scope):
                    for arg in call.args[:RUN_METHODS[call.func.attr]]:
                        heads = self.heads(mod, scope, arg, set())
                        if heads is None:
                            self.unresolved.append("%s:%d %s" % (name, call.lineno, ast.unparse(arg)))
                        for head in heads or ():
                            self.needs.setdefault(head, set()).add(name)
                            if id(call) not in tolerated:
                                self.required.add(head)
                        if heads and heads & SHELLS:
                            for script in self.scripts(mod, scope, arg):
                                for word in shell_commands(script):
                                    self.needs.setdefault(word, set()).add(name)
                                    self.required.add(word)
        return self

    def scripts(self, mod, scope, node):
        """The strings of an argv of `sh` (its `-c` text and the script it is given), names followed to strings."""
        elements = node.elts if isinstance(node, (ast.List, ast.Tuple)) else []
        out = []
        for element in elements[1:]:
            words = self.word(mod, scope, element, set()) or set()
            out.extend(w for w in words if any(c in w for c in " \n|;"))
        return out

    @staticmethod
    def _calls(scope):
        """The calls of `run`/`pipe` directly in `scope`, not in the functions nested in it (they are scopes too)."""
        stack = list(ast.iter_child_nodes(scope))
        while stack:
            node = stack.pop()
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and scope is not node:
                continue
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                    and node.func.attr in RUN_METHODS and node.args):
                yield node
            stack.extend(ast.iter_child_nodes(node))

    def heads(self, mod, scope, node, seen):
        """The possible first words of the argv `node`, or None when they cannot be read."""
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            return self.heads(mod, scope, node.left, seen)
        if isinstance(node, (ast.List, ast.Tuple)):
            if not node.elts:
                return None
            first = node.elts[0]
            if isinstance(first, ast.Starred):
                return self.heads(mod, scope, first.value, seen)
            return self.word(mod, scope, first, seen)
        if isinstance(node, ast.Name):
            return self.name(mod, scope, node.id, seen, lambda value, s, m=mod: self.heads(m, s, value, seen))
        if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name):
            return self.items(mod, scope, node.value.id, seen)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in mod.functions:
            return self.returns(mod, mod.functions[node.func.id], seen)
        return None

    def word(self, mod, scope, node, seen):
        """The value of the first word: a string, or a name that holds one."""
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return {node.value}
        if isinstance(node, ast.Name):
            return self.name(mod, scope, node.id, seen, lambda value, s, m=mod: self.word(m, s, value, seen))
        return None

    def name(self, mod, scope, ident, seen, follow):
        """A name, followed to what it is bound to: in the scope, a loop, a parameter, the module, another module."""
        key = (mod.name, getattr(scope, "name", None), ident)
        if key in seen:
            return None
        seen = seen | {key}
        found = []
        for node in ast.walk(scope):
            if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == ident for t in node.targets):
                found.append(follow(node.value, scope))
            elif isinstance(node, (ast.For, ast.comprehension)):
                found.extend(self.loop(mod, scope, node, ident, follow))
        if isinstance(scope, ast.FunctionDef) and ident in [a.arg for a in scope.args.args]:
            found.extend(self.callers(mod, scope, ident, seen))
        if not found and ident in mod.constants:
            found.append(follow(mod.constants[ident], mod.tree))
        if not found and ident in mod.imported and mod.imported[ident] in _modules(PACKAGE):
            value = getattr(importlib.import_module("smartsnap." + mod.imported[ident]), ident, None)
            if isinstance(value, str):
                found.append({value})
            elif isinstance(value, (list, tuple)) and value and isinstance(value[0], str):
                found.append({value[0]})
        if not found or any(f is None for f in found):
            return None
        return set().union(*found)

    def loop(self, mod, scope, node, ident, follow):
        """`for x in ITER` or `for a, x in ITER`: what x is bound to in each element of ITER."""
        target = node.target
        if isinstance(target, ast.Name) and target.id == ident:
            position = None
        elif isinstance(target, ast.Tuple) and any(isinstance(e, ast.Name) and e.id == ident for e in target.elts):
            position = [isinstance(e, ast.Name) and e.id == ident for e in target.elts].index(True)
        else:
            return []
        iterable = node.iter
        if isinstance(iterable, ast.Name) and iterable.id in mod.constants:
            iterable = mod.constants[iterable.id]
        if not isinstance(iterable, (ast.List, ast.Tuple)):
            return [None]
        out = []
        for element in iterable.elts:
            if position is not None:
                element = element.elts[position] if isinstance(element, (ast.List, ast.Tuple)) else None
            out.append(follow(element, scope) if element is not None else None)
        return out

    def callers(self, mod, function, param, seen):
        """A parameter: what every call of the function in its module passes for it."""
        index = [a.arg for a in function.args.args].index(param)
        out = []
        for scope in [mod.tree] + list(mod.functions.values()):
            for node in ast.walk(scope):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == function.name:
                    passed = [k.value for k in node.keywords if k.arg == param]
                    passed = passed or (node.args[index:index + 1] if len(node.args) > index else [])
                    out.append(self.heads(mod, scope, passed[0], seen) if passed else None)
        return out or [None]

    def items(self, mod, scope, ident, seen):
        """`d[k]`: the argv stored into d, where d is what a function of the module builds."""
        for node in ast.walk(scope):
            if (isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == ident for t in node.targets)
                    and isinstance(node.value, ast.Call) and isinstance(node.value.func, ast.Name)
                    and node.value.func.id in mod.functions):
                builder = mod.functions[node.value.func.id]
                stored = [n.value for n in ast.walk(builder) if isinstance(n, ast.Assign)
                          and all(isinstance(t, ast.Subscript) for t in n.targets)]
                heads = [self.heads(mod, builder, value, seen) for value in stored]
                if heads and all(h is not None for h in heads):
                    return set().union(*heads)
        return None

    def returns(self, mod, function, seen):
        values = [n.value for n in ast.walk(function) if isinstance(n, ast.Return) and n.value is not None]
        heads = [self.heads(mod, function, v, seen) for v in values]
        return set().union(*heads) if heads and all(h is not None for h in heads) else None


SHELLS = {"sh", "bash"}
SHELL_BUILTINS = {"cd", "echo", "set", "export", "exec", "printf", "test", "[", "true", "false", "read", "exit",
                  "return", "shift", "trap", "local", "unset", ":"}
RUNS_ITS_ARGUMENT = {"exec", "xargs", "nice", "env", "nohup"}  # the next word that is not an option is a command


def shell_commands(script):
    """The commands a shell script runs: the first word of each simple command, past assignments, builtins and
    the commands that run their argument (`xargs -0 -r sha256sum` -> sha256sum). Comments are skipped."""
    lexer = shlex.shlex(script, posix=True, punctuation_chars=";|&()<>")
    lexer.commenters = "#"
    lexer.whitespace = " \t"
    found, start = [], True
    for token in list(lexer) + [";"]:
        if token == "\n" or set(token) <= set(";|&()"):
            start = True
            continue
        if set(token) <= set("<>"):
            start = None  # the next word is a file
            continue
        if start is None:
            start = False
            continue
        if not start:
            continue
        if "=" in token and token.split("=")[0].isidentifier():
            continue
        if token in RUNS_ITS_ARGUMENT:
            if token not in SHELL_BUILTINS:
                found.append(token)  # it is a command itself, and so is what it runs
            continue
        if token.startswith("-"):
            continue
        start = False
        if token not in SHELL_BUILTINS and not token.startswith("$"):
            found.append(token)
    return sorted(set(found))


def interpreter(path):
    """The words of the first line of a script (`#!/usr/bin/env python3` -> ["/usr/bin/env", "python3"])."""
    with open(path, "rb") as fh:
        line = fh.readline().decode("utf-8", "replace").strip()
    return shlex.split(line[2:]) if line.startswith("#!") else []


def carried():
    """The files the program puts on a system and runs, by the path the code runs them at: itself and btrbk (E.11).
    The source of each is the file a restore or an install copies; btrbk's is the host's (vm.HOST_BTRBK), absent
    in a clone without it, and then left out (the test says so)."""
    sys.path.insert(0, os.path.join(ROOT, "src"))
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    from smartsnap import render
    import vm
    return {render.INSTALL_BIN: os.path.join(ROOT, "build", "smartsnap"), render.BTRBK_BIN: vm.HOST_BTRBK,
            "btrbk": vm.HOST_BTRBK}


def needs():
    """{name: [who needs it]}: the commands of the code (by module) and the interpreters of the carried files; the
    carried files themselves are not asked of the system. Also the sites that could not be read and the carried
    files that are not here to read."""
    resolver = Resolver().run()
    files = carried()
    out, missing = {}, []
    for head, modules in resolver.needs.items():
        if head in files:
            continue
        out.setdefault(head, set()).update(sorted(modules))
        if head not in resolver.required:
            out[head].add(OPTIONAL)
    for path, source in files.items():
        if not os.path.exists(source):
            missing.append(source)
            continue
        for word in interpreter(source)[:2]:
            if not word.startswith("-"):
                out.setdefault(word, set()).add("the first line of %s" % os.path.basename(path))
    return {k: sorted(v) for k, v in sorted(out.items())}, resolver.unresolved, sorted(set(missing))


OPTIONAL = "(optional: the program goes on without it)"


def required(wanted):
    """The names of `needs()` that a system must have."""
    return sorted(n for n, who in wanted.items() if OPTIONAL not in who)


def fixture(name):
    return os.path.join(FIXTURES, "environment-%s.json" % name)


def load_records():
    """{name: record} of every recorded system."""
    out = {}
    for f in sorted(os.listdir(FIXTURES)):
        if f.startswith("environment-") and f.endswith(".json"):
            with open(os.path.join(FIXTURES, f), encoding="utf-8") as fh:
                out[f[len("environment-"):-len(".json")]] = json.load(fh)
    return out


PROBE = 'for c in %s; do if command -v "$c" >/dev/null 2>&1; then printf "%%s\\t%%s\\n" "$c" "$(command -v "$c")"; ' \
        'else printf "%%s\\t\\n" "$c"; fi; done'


def parse_probe(text):
    """The lines of PROBE: `name<TAB>path`, the path empty when the system lacks it."""
    out = {}
    for line in text.splitlines():
        name, _, path = line.partition("\t")
        if name:
            out[name] = path or None
    return out


def record(name):
    """Boot an overlay of the base `name` (E.19) and record what it has of the needs, with its os-release."""
    os.environ["SMARTSNAP_VM_BASE"] = name
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import vm
    vm.BASE, vm.BASE_VARS = vm.base_names()
    wanted, _, _ = needs()
    with vm.VM(name="environment-" + name) as v:
        present = parse_probe(v.ssh(PROBE % " ".join(shlex.quote(w) for w in wanted)).stdout)
        release = dict(line.split("=", 1) for line in v.ssh("cat /etc/os-release").stdout.splitlines() if "=" in line)
    data = {"about": "What the system of the VM base `%s` has of the needs of tools/environment.py (E.5, ADR-0091); "
                     "written by `tools/environment.py record %s`, never by hand." % (name, name),
            "format": 1, "recorded": datetime.date.today().isoformat(),
            "system": {k: release[k].strip('"') for k in ("NAME", "VERSION_ID", "OSTREE_VERSION", "IMAGE_ID")
                       if k in release},
            "present": present}
    with open(fixture(name), "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1, sort_keys=True)
        fh.write("\n")
    print("recorded %s: %d of %d present" % (fixture(name), sum(1 for p in present.values() if p), len(present)))


def main(argv):
    if argv[:1] == ["needs"]:
        wanted, unresolved, missing = needs()
        for name, who in wanted.items():
            print("%-16s %s" % (name, ", ".join(who)))
        for site in unresolved:
            print("unresolved: %s" % site)
        for source in missing:
            print("not here to read: %s" % source)
        return 1 if unresolved else 0
    if len(argv) == 2 and argv[0] == "record":
        record(argv[1])
        return 0
    print(__doc__.strip().splitlines()[2:4] and __doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
