#!/usr/bin/env python3
"""M17 step 4, the owners of the policies: the calls of the standard library that carry a decision of the whole
program, by module of src/smartsnap/, as JSON on stdout. Used for this step only; it goes with the folder to history/.

    python3 spec/changes/m17-inventory-of-prior-art/scan_policies.py > /tmp/scan.json
"""
import ast
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
SRC = os.path.join(ROOT, "src", "smartsnap")

# The kind of each call, by its dotted name after the imports are resolved. A prefix ends with a dot.
KINDS = {
    "serialize": ["json.dump", "json.dumps"],
    "parse json": ["json.load", "json.loads"],
    "parse toml": ["tomllib."],
    "replace": ["os.replace", "os.rename", "shutil.move"],
    "fsync": ["os.fsync", "os.sync"],
    "delete": ["os.remove", "os.unlink", "os.rmdir", "shutil.rmtree"],
    "mode or owner": ["os.chmod", "os.chown", "os.fchmod", "os.fchown", "os.umask"],
    "make directory": ["os.makedirs", "os.mkdir"],
    "process": ["subprocess.", "os.system", "os.popen", "os.exec", "os.spawn", "os.fork", "os.kill"],
    "exit": ["sys.exit", "os._exit"],
    "stream": ["sys.stderr.write", "sys.stdout.write", "sys.stdout.flush", "sys.stderr.flush"],
    "terminal": ["input", "os.isatty", "sys.stdin.", "getpass."],
    "time now": ["time.time", "time.localtime", "time.gmtime", "datetime.datetime.now", "datetime.datetime.utcnow",
                 "datetime.date.today", "time.monotonic"],
    "time format": ["time.strftime", "time.strptime", "datetime.datetime.strptime", "datetime.datetime.fromtimestamp",
                    "datetime.datetime.fromisoformat"],
    "environment": ["os.environ", "os.getenv", "os.putenv"],
    "lock": ["fcntl."],
    "temporary": ["tempfile."],
    "log": ["logging."],
    "hash": ["hashlib."],
    "archive": ["tarfile.", "zipfile."],
    "identity": ["os.getuid", "os.geteuid", "pwd.", "grp."],
}


class Scan(ast.NodeVisitor):
    def __init__(self):
        self.alias = {}
        self.found = []  # (kind, name, line)

    def visit_Import(self, node):
        for a in node.names:
            self.alias[a.asname or a.name.split(".")[0]] = a.name if a.asname else a.name.split(".")[0]

    def visit_ImportFrom(self, node):
        if node.module and not node.level:
            for a in node.names:
                self.alias[a.asname or a.name] = "%s.%s" % (node.module, a.name)

    def dotted(self, node):
        parts = []
        while isinstance(node, ast.Attribute):
            parts.append(node.attr)
            node = node.value
        if not isinstance(node, ast.Name):
            return None
        head = self.alias.get(node.id, node.id)
        return ".".join([head] + parts[::-1])

    def note(self, name, line):
        for kind, names in KINDS.items():
            if any(name == n or (n.endswith(".") and name.startswith(n)) or (n.endswith("exec") and
                   name.startswith(n)) or (n.endswith("spawn") and name.startswith(n)) for n in names):
                self.found.append((kind, name, line))
                return

    def visit_Call(self, node):
        name = self.dotted(node.func)
        if name:
            if name in ("open", "io.open", "os.open"):
                mode = node.args[1] if len(node.args) > 1 else next(
                    (k.value for k in node.keywords if k.arg in ("mode", "flags")), None)
                text = ast.unparse(mode) if mode is not None else "r"
                if name == "os.open" or any(c in text for c in "wax+"):
                    self.found.append(("write file", "%s(%s)" % (name, text), node.lineno))
            elif name.endswith((".write_text", ".write_bytes")):
                self.found.append(("write file", name, node.lineno))
            elif name == "print":
                to = next((ast.unparse(k.value) for k in node.keywords if k.arg == "file"), "stdout")
                self.found.append(("print", "print(file=%s)" % to, node.lineno))
            else:
                self.note(name, node.lineno)
        self.generic_visit(node)

    def visit_Attribute(self, node):
        name = self.dotted(node)
        if name and name.startswith("os.environ") and not isinstance(getattr(node, "parent", None), ast.Call):
            self.found.append(("environment", "os.environ", node.lineno))
        self.generic_visit(node)

    def visit_Raise(self, node):
        if node.exc is not None and "SystemExit" in ast.unparse(node.exc):
            self.found.append(("exit", "raise SystemExit", node.lineno))
        self.generic_visit(node)


def main():
    result = {}
    for name in sorted(os.listdir(SRC)):
        if not name.endswith(".py"):
            continue
        with open(os.path.join(SRC, name), encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        scan = Scan()
        for node in ast.walk(tree):  # imports first, wherever they are
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                scan.visit(node)
        scan.visit(tree)
        for kind, call, line in scan.found:
            result.setdefault(kind, {}).setdefault(name[:-3], []).append("%d %s" % (line, call))
    json.dump(result, sys.stdout, indent=1, sort_keys=True)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
