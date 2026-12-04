#!/usr/bin/env python3
"""What the program needs of a system, derived, against what each system has, recorded (spec E.5, ADR-0091).

    python3 tools/environment.py needs            # the commands the code runs, the interpreters of the carried files
    python3 tools/environment.py record NAME      # boot the VM base NAME (E.19) and record what it has
    python3 tools/environment.py record NAME --image REF   # the same from an image run as a container

The needs are not written by hand: the commands are read from the code (the argv given to `Runner.run` and
`Runner.pipe`, followed through names, loops, helpers and the functions that build them), and the interpreters
from the first line of each file the program puts on a system, found as the writes of an executable file in the
code (itself and btrbk, ADR-0092). A command the reading cannot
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
LANGUAGES = os.path.join(ROOT, "spec", "data", "languages.json")
RUN_METHODS = {"run": 1, "pipe": 2}  # the methods of the runner and how many of their first arguments are argv
NOT_THE_PROGRAM = {"runner"}         # the runner passes on what it is given


def _modules(package):
    return sorted(f[:-3] for f in os.listdir(package) if f.endswith(".py"))


class _Module:
    """One module, parsed, with what the resolver needs: its functions, its module-level assignments, its imports."""

    def __init__(self, package, name):
        self.name = name
        with open(os.path.join(package, name + ".py"), encoding="utf-8") as fh:
            self.source = fh.read()
        self.tree = ast.parse(self.source)
        self.functions = {n.name: n for n in ast.walk(self.tree) if isinstance(n, ast.FunctionDef)}
        self.constants = {}
        for node in self.tree.body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                self.constants[node.targets[0].id] = node.value
        self.imported = {}
        for node in self.tree.body:
            if isinstance(node, ast.ImportFrom) and node.level == 1:
                for alias in node.names:  # `from . import NAME`: a value of the package itself
                    self.imported[alias.asname or alias.name] = node.module or "__init__"


FAILURES = {"Failure", "ProgramError", "OSError", "FileNotFoundError", "Exception"}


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
        if isinstance(node, ast.JoinedStr):
            return self.joined(mod, scope, node, seen)
        if isinstance(node, ast.Name):
            return self.name(mod, scope, node.id, seen, lambda value, s, m=mod: self.word(m, s, value, seen))
        return None

    def joined(self, mod, scope, node, seen):
        """An f-string with each of its names replaced by the one string it holds; otherwise None."""
        text = ""
        for part in node.values:
            words = self.word(mod, scope, part.value if isinstance(part, ast.FormattedValue) else part, seen)
            if not words or len(words) != 1:
                return None
            text += next(iter(words))
        return {text}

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


EXECUTABLE = 0o111
DIRECTORY_CALLS = {"makedirs", "mkdir"}
# What a write of an executable file can name as the file it carries: a path constant or the function that finds
# the file, each the name of the carried file it means. A write that names none of them, or two, fails the test.
CARRIED_BY = {"INSTALL_BIN": "atom-restore", "BTRBK_BIN": "btrbk", "built_file": "atom-restore"}


def _parents(tree):
    out = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            out[child] = node
    return out


def _directory_modes(func):
    """The ids of the mode literals of `os.chmod(p, m)` where the same function made `p` a directory: the mode of a
    directory, not of a file."""
    made = {ast.dump(c.args[0]) for c in ast.walk(func) if isinstance(c, ast.Call) and c.args
            and getattr(c.func, "attr", getattr(c.func, "id", None)) in DIRECTORY_CALLS}
    return {id(c.args[1]) for c in ast.walk(func) if isinstance(c, ast.Call) and len(c.args) > 1
            and getattr(c.func, "attr", None) == "chmod" and ast.dump(c.args[0]) in made}


def _names(node):
    return {n.id if isinstance(n, ast.Name) else n.attr for n in ast.walk(node) if isinstance(n, (ast.Name, ast.Attribute))}


def _carried_by(node, func):
    """The carried files a node names: directly, or through a local name assigned from a call of a function of
    CARRIED_BY (`tool = built_file(argv0)`)."""
    names = _names(node)
    direct = {CARRIED_BY[n] for n in names if n in CARRIED_BY}
    if direct:
        return direct
    out = set()
    for stmt in ast.walk(func):
        if isinstance(stmt, ast.Assign) and any(isinstance(t, ast.Name) and t.id in names for t in stmt.targets):
            out |= {CARRIED_BY[n] for n in _names(stmt.value) if n in CARRIED_BY}
    return out


def executable_writes(package=PACKAGE):
    """[(site, carried file or None)] for every mode literal with an execute bit in the code that is not a mask
    (`st_mode & 0o7777`) or the mode of a directory: the writes of an executable file. The carried file is the one
    the nearest enclosing expression or statement names (CARRIED_BY)."""
    out = []
    for name in _modules(package):
        mod = _Module(package, name)
        parents = _parents(mod.tree)
        funcs = [n for n in ast.walk(mod.tree) if isinstance(n, (ast.FunctionDef, ast.Module))]
        for func in funcs:
            directory = _directory_modes(func)
            for node in ast.walk(func):
                if not (isinstance(node, ast.Constant) and type(node.value) is int and node.value & EXECUTABLE
                        and node.value <= 0o7777):
                    continue
                if not _is_mode_literal(mod, node) or id(node) in directory:
                    continue
                parent = parents.get(node)
                if isinstance(parent, ast.BinOp) and isinstance(parent.op, ast.BitAnd):
                    continue  # a mask
                if isinstance(parent, ast.Call) and getattr(parent.func, "attr", getattr(parent.func, "id", None)) \
                        in DIRECTORY_CALLS:
                    continue
                if isinstance(parent, ast.keyword) and parent.arg == "mode" and \
                        getattr(parents[parent].func, "attr", None) in DIRECTORY_CALLS:
                    continue
                if _nearest_function(node, parents) is not func:
                    continue
                kinds, up = set(), node
                while up is not func and not kinds:
                    up = parents[up]
                    kinds = _carried_by(up, func)
                site = "%s:%d" % (name, node.lineno)
                out.append((site, kinds.pop() if len(kinds) == 1 else None))
    return sorted(out)


def _is_mode_literal(mod, node):
    """A number written in octal in the source (`0o755`): a mode, not a count."""
    segment = ast.get_source_segment(mod.source, node) or ""
    return segment.lower().startswith("0o")


def _nearest_function(node, parents):
    while node in parents:
        node = parents[node]
        if isinstance(node, ast.FunctionDef):
            return node
    return node


ELF_MACHINES = {3: "i386", 62: "x86_64", 40: "arm", 183: "aarch64", 243: "riscv64", 21: "ppc64"}


def file_kind(path):
    """("script", [interpreter words]), ("elf", {"machine", "loader", "glibc"}) or ("unknown", None): what runs a
    file, by its first bytes, as the kernel decides it (binfmt: `#!` and ELF are the kinds the images use)."""
    with open(path, "rb") as fh:
        head = fh.read(4)
    if head[:2] == b"#!":
        return "script", interpreter(path)
    if head == b"\x7fELF":
        return "elf", elf_info(path)
    return "unknown", None


def elf_info(path):
    """The machine, the loader (PT_INTERP) and the newest GLIBC_ version an ELF file asks for (its version needs, as
    auditwheel reads them; by `readelf`, None when the host has none)."""
    import re
    import struct
    import subprocess
    with open(path, "rb") as fh:
        data = fh.read()
    is64, little = data[4] == 2, data[5] == 1
    end = "<" if little else ">"
    machine = struct.unpack_from(end + "H", data, 18)[0]
    if is64:
        phoff, = struct.unpack_from(end + "Q", data, 32)
        phentsize, phnum = struct.unpack_from(end + "HH", data, 54)
    else:
        phoff, = struct.unpack_from(end + "I", data, 28)
        phentsize, phnum = struct.unpack_from(end + "HH", data, 42)
    loader = None
    for i in range(phnum):
        at = phoff + i * phentsize
        if struct.unpack_from(end + "I", data, at)[0] == 3:  # PT_INTERP
            off, size = struct.unpack_from(end + ("QQQQ" if is64 else "IIII"), data, at + (8 if is64 else 4))[0::3]
            loader = data[off:off + size].rstrip(b"\0").decode()
    try:
        out = subprocess.run(["readelf", "--version-info", "--wide", path], capture_output=True, text=True,
                             check=True).stdout
        versions = sorted({tuple(int(p) for p in v.split(".")) for v in re.findall(r"Name: GLIBC_([0-9.]+)", out)})
        glibc = ".".join(map(str, versions[-1])) if versions else None
    except (OSError, subprocess.CalledProcessError):
        glibc = None
    return {"machine": ELF_MACHINES.get(machine, str(machine)), "loader": loader, "glibc": glibc}


def language_of(kind, info):
    """The language a file of this kind is run by: the interpreter's name (`/usr/bin/env python3` -> python3,
    `/usr/bin/perl` -> perl), "elf" for a binary, None for a file nothing here knows how to run."""
    if kind == "script" and info:
        words = [w for w in info if not w.startswith("-")]
        name = os.path.basename(words[0])
        return words[1] if name == "env" and len(words) > 1 else name
    if kind == "elf":
        return "elf"
    return None


def languages():
    """{language: [what is run by it]}: the language of each carried file, and the shells the code gives scripts
    to; a carried file of unknown kind is named as None."""
    out = {}
    for name, source in carried().items():
        if os.path.exists(source):
            kind, info = file_kind(source)
            out.setdefault(language_of(kind, info), set()).add(name)
    for head, modules in Resolver().run().needs.items():
        if head in SHELLS:
            out.setdefault(head, set()).update("the scripts of %s" % m for m in modules)
    return {k: sorted(v) for k, v in out.items()}


def load_languages():
    with open(LANGUAGES, encoding="utf-8") as fh:
        return {row["name"]: row for row in json.load(fh)["languages"]}


_BUILT = []


def built():
    """The single file of the program, built now from the sources (tools/build.py, reproducible), so that what is
    read of it is the code as it is, not a build/ left from before."""
    if not _BUILT:
        import tempfile
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import build
        path = os.path.join(tempfile.mkdtemp(prefix="atom-restore-environment-"), "atom-restore")
        build.build(path)
        _BUILT.append(path)
    return _BUILT[0]


def carried():
    """{name: source} of the files the program puts on a system and runs (E.11), from the writes of executable files
    in the code (`executable_writes`). The source of `atom-restore` is the single file built now; that of btrbk the
    host's (vm.HOST_BTRBK), absent in a clone without it, and then left out (the test says so)."""
    sys.path.insert(0, os.path.join(ROOT, "tools"))
    import vm
    sources = {"atom-restore": built, "btrbk": lambda: vm.HOST_BTRBK}
    return {kind: sources[kind]() for _, kind in executable_writes() if kind}


PYTHON_IMPORT_FAILURES = {"ImportError", "ModuleNotFoundError", "Exception"}


def python_modules(path):
    """{module: required} of a Python file or a zipapp: the top-level names of its absolute imports, without its own
    packages; an import inside a `try` that catches its failure is not required (the code goes on without it)."""
    import zipfile
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            texts = [z.read(n).decode("utf-8") for n in z.namelist() if n.endswith(".py")]
            own = {n.split("/")[0].removesuffix(".py") for n in z.namelist()}
    else:
        with open(path, encoding="utf-8") as fh:
            texts, own = [fh.read()], set()
    out = {}
    for text in texts:
        tree = ast.parse(text)
        optional = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Try) and any(
                    _names(h.type) & PYTHON_IMPORT_FAILURES for h in node.handlers if h.type is not None):
                optional.update(id(n) for stmt in node.body for n in ast.walk(stmt))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [a.name.split(".")[0] for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module.split(".")[0]]
            else:
                continue
            for name in names:
                if name not in own:
                    out[name] = out.get(name, False) or id(node) not in optional
    return out


def perl_modules(path):
    """{module: required} of a Perl script: `use Module` is required, a `require Module` inside an `eval` is not (the
    script goes on without it, as btrbk does for Data::Dumper or IO::AIO); a version (`use 5.010`) is no module."""
    import re
    out = {}
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            code = line.split("#", 1)[0]
            for word, name in re.findall(r"\b(use|require)\s+([A-Za-z][\w:]*)\s*[;( qw]", code + " "):
                if word == "use" and code.strip().startswith("use"):
                    out[name] = True
                elif word == "require":
                    out[name] = out.get(name, False) or "eval" not in code
    return out


MODULE_READERS = {"python": python_modules, "perl": perl_modules}


def module_need(language, module):
    """The name of a module as a need, as rpm writes it: `perl(Time::Local)`, `python3(json)`."""
    return "%s(%s)" % (language, module)


def split_module_need(name):
    """(language, module) of a module need, or None for a command or a path."""
    if name.endswith(")") and "(" in name and not name.startswith("/"):
        language, _, module = name[:-1].partition("(")
        return language, module
    return None


def carried_commands():
    """The words a command of the code names a carried file by: its name and the paths of CARRIED_BY."""
    sys.path.insert(0, os.path.join(ROOT, "src"))
    from smartsnap import render
    out = set(CARRIED_BY.values())
    for constant in CARRIED_BY:
        value = getattr(render, constant, None)
        if isinstance(value, str):
            out.add(value)
    return out


def needs():
    """{name: [who needs it]}: the commands of the code (by module) and the interpreters of the carried files; the
    carried files themselves are not asked of the system. Also the sites that could not be read and the carried
    files that are not here to read."""
    resolver = Resolver().run()
    files = carried()
    commands = carried_commands()
    rows = load_languages()
    out, missing = {}, []
    for head, modules in resolver.needs.items():
        if head in commands:
            continue
        out.setdefault(head, set()).update(sorted(modules))
        if head not in resolver.required:
            out[head].add(OPTIONAL)
    for path, source in files.items():
        if not os.path.exists(source):
            missing.append(source)
            continue
        kind, info = file_kind(source)
        if kind == "script":
            for word in info[:2]:
                if not word.startswith("-"):
                    out.setdefault(word, set()).add("the first line of %s" % path)
        elif kind == "elf" and info["loader"]:
            out.setdefault(info["loader"], set()).add("the loader of %s" % path)
        row = rows.get(language_of(kind, info))
        if row and row["modules"]:
            for module, needed in MODULE_READERS[row["modules"]](source).items():
                out.setdefault(module_need(row["name"], module), set()).add(path if needed else OPTIONAL)
    unplaced = ["%s a write of an executable file that names no carried file (CARRIED_BY)" % site
                for site, kind in executable_writes() if kind is None]
    return {k: sorted(v) for k, v in sorted(out.items())}, resolver.unresolved + unplaced, sorted(set(missing))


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
# How a system is asked for a module, by the `modules` of a language's row: the argv prints where the module is.
MODULE_PROBES = {
    "python": ["-c", "import importlib, sys; m = importlib.import_module(sys.argv[1]); "
                     "print(getattr(m, '__file__', None) or 'built-in')"],
    "perl": ["-e", 'my $m = shift; (my $f = "$m.pm") =~ s{::}{/}g; require $f; print $INC{$f}'],
}


def probe_script(wanted):
    """The shell script that asks a system for every need: `command -v` for a command or a path, the language's
    interpreter for a module; one line `need<TAB>where` each, `where` empty when the system lacks it."""
    rows = load_languages()
    commands = [w for w in wanted if split_module_need(w) is None]
    lines = [PROBE % " ".join(shlex.quote(w) for w in commands)] if commands else []
    for need in wanted:
        split = split_module_need(need)
        if split is None:
            continue
        language, module = split
        argv = [language] + MODULE_PROBES[rows[language]["modules"]] + [module]
        lines.append('if w=$(%s 2>/dev/null); then printf "%%s\\t%%s\\n" %s "$w"; else printf "%%s\\t\\n" %s; fi'
                     % (shlex.join(argv), shlex.quote(need), shlex.quote(need)))
    return "\n".join(lines) + "\n"


def parse_probe(text):
    """The lines of PROBE: `name<TAB>path`, the path empty when the system lacks it."""
    out = {}
    for line in text.splitlines():
        name, _, path = line.partition("\t")
        if name:
            out[name] = path or None
    return out


def versions_script():
    """The shell script that asks a system the version of each language of spec/data/languages.json that has a way
    to ask it: one line `language<TAB>version` each, the version empty when the system lacks the language."""
    lines = []
    for name, row in sorted(load_languages().items()):
        if row["version"]:
            lines.append('if v=$(%s 2>/dev/null); then printf "%%s\\t%%s\\n" %s "$v"; else printf "%%s\\t\\n" %s; fi'
                         % (shlex.join(row["version"]), shlex.quote(name), shlex.quote(name)))
    return "\n".join(lines) + "\n"


def _release(text):
    release = dict(line.split("=", 1) for line in text.splitlines() if "=" in line)
    return {k: release[k].strip('"').strip("'") for k in ("NAME", "VERSION_ID", "OSTREE_VERSION", "IMAGE_ID")
            if k in release}


def record(name, image=None):
    """Record what the system `name` has of the needs, the versions of its languages and its os-release: from an
    overlay of the VM base `name` (E.19), or with `image` from that image run as a container, without installing it
    (`podman run --rm`, Fedora bootc), for a system with no VM base."""
    import subprocess
    wanted, _, _ = needs()
    script = probe_script(wanted) + "echo '## versions'\n" + versions_script() + "echo '## release'\ncat /etc/os-release\n"
    if image:
        out = subprocess.run(["podman", "run", "--rm", "--network=none", "--entrypoint", "sh", image, "-c", script],
                             capture_output=True, text=True, check=True).stdout
        source = {"container": image}
    else:
        os.environ["VMTEST_BASE"] = name
        sys.path.insert(0, os.path.join(ROOT, "tools"))
        import vm
        vm.BASE, vm.BASE_VARS = vm.base_names()
        with vm.VM(name="environment-" + name) as v:
            out = v.ssh(script).stdout
        source = {"vm": name}
    probe, _, rest = out.partition("## versions\n")
    versions, _, release = rest.partition("## release\n")
    present = parse_probe(probe)
    data = {"about": "What the system `%s` has of the needs of tools/environment.py and the versions of its languages "
                     "(E.5, ADR-0091, ADR-0092); written by `tools/environment.py record %s`, never by hand."
                     % (name, name),
            "format": 2, "recorded": datetime.date.today().isoformat(), "source": source,
            "system": _release(release), "present": present, "versions": parse_probe(versions)}
    with open(fixture(name), "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1, sort_keys=True)
        fh.write("\n")
    print("recorded %s: %d of %d present; %s" % (fixture(name), sum(1 for p in present.values() if p), len(present),
                                                 data["versions"]))


def version_tuple(text):
    """(3, 14, 2) of "3.14.2" or "v5.42.3"; None for no version."""
    import re
    found = re.match(r"v?(\d+(?:\.\d+)*)", text or "")
    return tuple(int(p) for p in found.group(1).split(".")) if found else None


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
    if len(argv) == 4 and argv[0] == "record" and argv[2] == "--image":
        record(argv[1], image=argv[3])
        return 0
    print(__doc__.strip().splitlines()[2:4] and __doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
