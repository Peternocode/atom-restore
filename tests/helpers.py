"""Everything the tests share (spec E.15): the test doubles of the boundaries, the temporary system root,
the recorded fixtures.

A test double replaces a boundary of the program, never a part of it: `FakeRunner` is the real `Runner` with
only the start of the process replaced, the system root is a real directory behind the real `Host`, the clock
is the `now` of the real `Context`. What a test expects comes from the spec, from a recording, or is written
out in the test. It is never computed by the code under test.
"""
import collections
import contextlib
import datetime
import hashlib
import io
import json
import logging
import os
import subprocess
import sys
import warnings
import tarfile
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURES = os.path.join(ROOT, "tests", "fixtures")
SRC = os.path.join(ROOT, "src")
SPEC_DIR = os.path.join(ROOT, "spec")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from smartsnap import config, context, errors, runner  # noqa: E402

os.environ["TZ"] = "UTC"  # a name put aside carries the local time (ADR-0086): the same on every machine
time.tzset()

FIXED_NOW = datetime.datetime(2026, 11, 15, 10, 0, 0, tzinfo=datetime.timezone.utc)
POOL = "/var/mnt/btr_pool"
# The smallest /etc/passwd with the user of the tests; the recorded one is the fixture `etc-passwd`.
PASSWD = "root:x:0:0:root:/root:/bin/bash\npedro:x:1000:1000::/home/pedro:/bin/bash\n"


def fixture(name, binary=False):
    with open(os.path.join(FIXTURES, name), "rb" if binary else "r", **({} if binary else {"encoding": "utf-8"})) as fh:
        return fh.read()


# --- processes ---------------------------------------------------------------------------------------

class FakeRunner(runner.Runner):
    """The real `Runner`, answering from a list of (argv_prefix, returncode, stdout, stderr) instead of
    starting a process. The first matching rule wins; a command without a rule fails the test.

    `calls` is every command that was asked for, with its `mutating` flag, also in a dry run (where the
    real code then does not start it). `missing` names programs that are not installed.
    """

    def __init__(self, rules, dry_run=False, missing=()):
        super().__init__(dry_run)
        self.rules = [(tuple(p), rc, out, err) for p, rc, out, err in rules]
        self.missing = set(missing)
        self.calls = []
        self.inputs = []  # what was given on stdin, parallel to `calls` (a secret must go here, never into argv)

    def run(self, argv, **kwargs):
        self.calls.append((list(argv), kwargs.get("mutating", False)))
        self.inputs.append(kwargs.get("input"))
        return super().run(argv, **kwargs)

    def _spawn(self, argv, *, input, text, timeout):
        if argv[0] in self.missing:
            raise FileNotFoundError(argv[0])
        for prefix, rc, out, err in self.rules:
            if tuple(argv[:len(prefix)]) == prefix:
                return rc, _as(out, text), _as(err, text)
        raise AssertionError("unexpected command: %r" % argv)

    def pipe(self, first, second, **kwargs):
        self.calls.append((list(first) + ["|"] + list(second), kwargs.get("mutating", False)))
        self.inputs.append(None)
        return super().pipe(first, second, **kwargs)

    def _spawn_pipe(self, first, second, *, timeout):
        """A pipeline is answered by the rules like one command, `first + ["|"] + second`."""
        return self._spawn(list(first) + ["|"] + list(second), input=None, text=True, timeout=timeout)

    def mutating_calls(self):
        return [argv for argv, mutating in self.calls if mutating]


def _as(data, text):
    if text and isinstance(data, bytes):
        return data.decode()
    if not text and isinstance(data, str):
        return data.encode()
    return data


class FsRunner(FakeRunner):
    """`FakeRunner`, except that `cp`, `mv` and `mkdir` really run, on the temporary tree of `root`. A path
    outside it fails the test: a restore must never reach the real system from a test."""

    REAL = ("cp", "mv", "mkdir")

    def __init__(self, root, rules, **kwargs):
        super().__init__(rules, **kwargs)
        self.root = root

    def _spawn(self, argv, *, input, text, timeout):
        if argv[0] not in self.REAL:
            return super()._spawn(argv, input=input, text=text, timeout=timeout)
        for a in argv[1:]:
            assert not a.startswith("/") or a == self.root or a.startswith(self.root + os.sep), "outside the test tree: %r" % argv
        proc = subprocess.run(argv, capture_output=True, text=True)
        return proc.returncode, proc.stdout, proc.stderr


class SubvolumeRunner(FakeRunner):
    """`FakeRunner` with a model of btrfs subvolumes on a `World`'s tree, shared by the restore tests (E.15): each
    subvolume has an id, a UUID, a parent UUID, a received UUID and a read-only flag; `btrfs subvolume show` reports
    them, `mv -T` and `mv -T --exchange` rename the directories and the subvolumes below them, `sync` succeeds.
    `exchange=False` is an `mv` without `--exchange`; `fail` is one command (a prefix) that fails."""

    def __init__(self, world, rules=(), *, dry_run=False, exchange=True, fail=None):
        super().__init__(rules, dry_run=dry_run)
        self.world, self.exchange, self.fail = world, exchange, fail
        self.subvols = {}
        self.next_id = 300

    def add(self, path, sv_id, **kw):
        """A subvolume that exists before the test starts, with its directory."""
        self.world.mkdir(path)
        self.subvols[path] = dict({"id": sv_id, "uuid": "uuid-%d" % sv_id, "parent": "-", "received": "-",
                                   "ro": False}, **kw)

    def _new(self, path, **kw):
        """A subvolume the command under test made (its directory is already there)."""
        self.next_id += 1
        self.subvols[path] = dict({"id": self.next_id, "uuid": "uuid-%d" % self.next_id, "parent": "-",
                                   "received": "-", "ro": False}, **kw)

    def _rename_tree(self, old, new):
        for p in [p for p in self.subvols if p == old or p.startswith(old + "/")]:
            self.subvols[new + p[len(old):]] = self.subvols.pop(p)

    def _show(self, path):
        sv = self.subvols.get(path)
        if sv is None:
            return 1, "", "ERROR: Not a Btrfs subvolume"
        return 0, ("%s\n\tName: \t\t\t%s\n\tUUID: \t\t\t%s\n\tParent UUID: \t\t%s\n\tReceived UUID: \t\t%s\n"
                   "\tSubvolume ID: \t\t%d\n\tFlags: \t\t\t%s\n\tSnapshot(s):\n"
                   % (path, os.path.basename(path), sv["uuid"], sv["parent"], sv["received"], sv["id"],
                      "readonly" if sv["ro"] else "-")), ""

    def _spawn(self, argv, *, input, text, timeout):
        w = self.world
        if self.fail and argv[:len(self.fail)] == self.fail:
            return 1, "", "injected failure"
        if argv[:3] == ["btrfs", "subvolume", "show"]:
            return self._show(argv[3])
        if argv[:2] == ["mv", "--help"]:
            return 0, "  -T, --no-target-directory\n" + ("      --exchange  swap\n" if self.exchange else ""), ""
        if argv[:3] == ["mv", "-T", "--exchange"]:
            a, b = argv[3], argv[4]
            os.rename(w.path(a), w.path(a) + ".x")
            os.rename(w.path(b), w.path(a))
            os.rename(w.path(a) + ".x", w.path(b))
            self._rename_tree(a, a + ".x")
            self._rename_tree(b, a)
            self._rename_tree(a + ".x", b)
            return 0, "", ""
        if argv[:2] == ["mv", "-T"]:
            os.rename(w.path(argv[2]), w.path(argv[3]))
            self._rename_tree(argv[2], argv[3])
            return 0, "", ""
        if argv[0] == "sync":
            return 0, "", ""
        return super()._spawn(argv, input=input, text=text, timeout=timeout)


# --- the terminal ------------------------------------------------------------------------------------

class FakeStdin:
    """Standard input with the given text; `tty` says whether a person is there to be asked."""

    def __init__(self, tty, text=""):
        self.tty, self.lines = tty, text.splitlines(True)

    def isatty(self):
        return self.tty

    def readline(self):
        return self.lines.pop(0) if self.lines else ""


class Tty(io.StringIO):
    """A stream that is a terminal, and keeps what was written to it (the progress lines, ADR-0093, ADR-0115)."""

    def isatty(self):
        return True


Outcome = collections.namedtuple("Outcome", "code out err")


def config_json(**keys):
    """The text of a config.json of format 1 with these keys, the others left to their defaults (5.1, ADR-0083):
    `target` and `exclude` take lists of dicts."""
    return json.dumps(dict(keys, format=1), indent=2, sort_keys=True) + "\n"


def call(fn, *args, stdin=None, **kwargs):
    """Call a command handler the way `main` does and return Outcome(code, out, err).

    `code` is what the handler returned, or the ProgramError it raised (`main` turns that into an exit code).
    Without `stdin` nobody is at the terminal.
    """
    out, err = io.StringIO(), io.StringIO()
    with mock.patch.object(sys, "stdin", stdin or FakeStdin(False)), \
            contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = fn(*args, **kwargs)
        except errors.ProgramError as exc:
            code = exc
    return Outcome(code, out.getvalue(), err.getvalue())


# --- test cases --------------------------------------------------------------------------------------

PROGRAM_MODULES = r"smartsnap(\.|$)"


class TestCase(unittest.TestCase):
    """A test must be silent: what the code prints is either captured and checked, or the test fails. What the
    program calls that the running Python marks as deprecated fails the test too (ADR-0092): the early sign of what a
    later Python removes."""

    def run(self, result=None):
        self._leak_out, self._leak_err = io.StringIO(), io.StringIO()
        handlers = logging.root.handlers[:]
        self.addCleanup(self._nothing_leaked)  # registered first, so it runs after every other cleanup
        try:
            with contextlib.redirect_stdout(self._leak_out), contextlib.redirect_stderr(self._leak_err), \
                    warnings.catch_warnings():
                for category in (DeprecationWarning, PendingDeprecationWarning):
                    warnings.filterwarnings("error", category=category, module=PROGRAM_MODULES)
                return super().run(result)
        finally:
            logging.root.handlers[:] = handlers  # `main` installs a handler bound to the redirected stderr

    def _nothing_leaked(self):
        leaked = self._leak_out.getvalue() + self._leak_err.getvalue()
        if leaked:
            self.fail("the test let output through; capture it (helpers.call) and check it:\n" + leaked)


class World(TestCase):
    """A temporary system root: real files behind the real `Host`, a fixed clock, no process started.

    Paths are given as the program knows them (`/etc/fstab`); nothing can be written outside the root.
    """

    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = os.path.realpath(tmp.name)

    def path(self, p):
        full = os.path.normpath(os.path.join(self.root, p.lstrip("/")))
        assert full == self.root or full.startswith(self.root + os.sep), "outside the test root: %r" % p
        return full

    def put(self, p, text="", mode=None):
        full = self.path(p)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "wb" if isinstance(text, bytes) else "w") as fh:
            fh.write(text)
        if mode is not None:
            os.chmod(full, mode)
        return full

    def mkdir(self, p):
        os.makedirs(self.path(p), exist_ok=True)
        return self.path(p)

    def read(self, p):
        with open(self.path(p)) as fh:
            return fh.read()

    def exists(self, p):
        return os.path.lexists(self.path(p))

    def make_ctx(self, runner, cfg=None, *, euid=0, environ=None, hostname="testhost",
                 config_path=config.DEFAULT_CONFIG_PATH):
        return context.Context(runner, context.Host(self.root), cfg, euid, dict(environ or {}),
                               lambda: FIXED_NOW, hostname, config_path=config_path)


class Machine(World):
    """A World that looks like the installed system: the user `pedro`, the pool directory, the place of state.json,
    and `ctx(runner, cfg)` for the commands that read all of that."""

    def setUp(self):
        super().setUp()
        self.put("/etc/passwd", PASSWD)
        self.state_path = self.path("/var/lib/atom-restore/state.json")
        self.mkdir(POOL)

    def ctx(self, runner, cfg=None, **kw):
        return self.make_ctx(runner, cfg, **kw)


# --- the recorded machine (what `capture` reads; also used by `snapshot` and the command line) --------

def put_recorded_machine(world, *, crypttab=True, bluetooth_dir=True, product_uuid=False):
    """Fill the root of `world` with the recorded files of the development machine."""
    world.put("/etc/passwd", fixture("etc-passwd"))
    world.put("/etc/group", fixture("etc-group"))
    world.put("/etc/fstab", fixture("fstab"))
    world.put("/usr/lib/passwd", fixture("usr-lib-passwd"))
    world.put("/usr/lib/group", fixture("usr-lib-group"))
    if crypttab:
        world.put("/etc/crypttab", "luks-b9b80d18 UUID=b9b80d18 none discard\n")
    world.put("/sys/class/dmi/id/sys_vendor", "LENOVO\n")
    world.put("/sys/class/dmi/id/board_name", "LNVNB161216\n")
    world.put("/sys/class/dmi/id/product_name", "82B5\n")
    if product_uuid:
        world.put("/sys/class/dmi/id/product_uuid", "AAAA-BBBB\n")
    if bluetooth_dir:
        world.mkdir("/var/lib/bluetooth/b4:0e:de:96:17:65")
        world.mkdir("/var/lib/bluetooth/mesh")  # not an adapter address
    for sub in ("home/pedro/.local/share/Steam/steamapps/common", "home/pedro/.cache", "var/lib/machines"):
        world.mkdir(POOL + "/" + sub)


def capture_rules(**over):
    """Answers of the commands `capture` runs, from the recordings; `over` replaces one by its short name."""
    r = {
        "tar": (0, b"TARDATA", ""),
        "diff": (0, fixture("ostree-config-diff.txt"), ""),
        "status": (0, fixture("rpm-ostree-status.json"), ""),
        "kargs": (0, fixture("rpm-ostree-kargs.txt"), ""),
        "subvols": (0, fixture("btrfs-subvolume-list-nested.txt"), ""),
        "fp-system": (0, fixture("flatpak-system.txt"), ""),
        "fp-user": (0, "", ""),
    }
    r.update(over)
    return [
        (["tar"], *r["tar"]),
        (["ostree", "admin", "config-diff"], *r["diff"]),
        (["rpm-ostree", "status", "--json"], *r["status"]),
        (["rpm-ostree", "kargs"], *r["kargs"]),
        (["btrfs", "subvolume", "list"], *r["subvols"]),
        (["lsattr", "-d", POOL + "/home/pedro/.local/share/Steam/steamapps/common"], 0, fixture("lsattr-nocow.txt"), ""),
        (["lsattr", "-d"], 0, fixture("lsattr-cow.txt"), ""),
        (["flatpak", "list", "--system"], *r["fp-system"]),
        (["runuser", "-u", "pedro", "--", "env"], *r["fp-user"]),
        (["flatpak", "list", "--user"], *r["fp-user"]),
        (["bluetoothctl", "list"], 0, fixture("bluetoothctl-list.txt"), ""),
        (["selinuxenabled"], 0, "", ""),
        (["semanage", "export"], 0, fixture("semanage-export.txt"), ""),
    ]


def recorded_ctx(world, runner, *, user="pedro", euid=0, environ=None, **machine):
    """The context of a command on the recorded machine (see put_recorded_machine for `machine`)."""
    put_recorded_machine(world, **machine)
    return world.make_ctx(runner, config.Config(user=user), euid=euid, environ=environ)


# --- the spec as the source of what is expected (E.15) ------------------------------------------------

def spec_files():
    """The files of the spec in reading order, as the one text they were split from: the numbered files, then
    the notes of Appendix E. The index (`spec/README.md`) is not part of the text."""
    def md(directory):
        return [os.path.join(directory, n) for n in sorted(os.listdir(directory)) if n.endswith(".md")]
    top = [p for p in md(SPEC_DIR) if os.path.basename(p) != "README.md"]
    notes_dir = os.path.join(SPEC_DIR, "notes")
    notes = md(notes_dir)
    notes.sort(key=lambda p: (os.path.basename(p) != "README.md", p))  # the heading of Appendix E first
    return top + notes


def spec_data_files():
    """The JSON files of `spec/data/` (ADR-0079): data, not part of the text, but their prose is checked like it."""
    directory = os.path.join(SPEC_DIR, "data")
    return [os.path.join(directory, n) for n in sorted(os.listdir(directory)) if n.endswith(".json")]


def spec_lines():
    for path in spec_files():
        with open(path, encoding="utf-8") as fh:
            yield from fh


def spec_section(heading):
    """The text of the spec section whose heading line starts with `heading` (for example "## 8." or
    "### E.8"), up to the next heading of the same or a higher level. Headings inside code blocks do not count."""
    level = len(heading) - len(heading.lstrip("#"))
    out, inside, fenced = [], False, False
    for line in spec_lines():
        if line.startswith("```"):
            fenced = not fenced
        if not fenced and line.startswith("#"):
            if inside and len(line) - len(line.lstrip("#")) <= level:
                break
            if line.startswith(heading):
                inside = True
        if inside:
            out.append(line)
    if not out:
        raise AssertionError("the spec has no section %r" % heading)
    return "".join(out)


def code_blocks(text):
    """The fenced code blocks of a piece of the spec, each with the last non-empty line before it."""
    blocks, before, current = [], "", None
    for line in text.splitlines():
        if line.startswith("```"):
            if current is None:
                current = []
            else:
                blocks.append((before, "\n".join(current) + "\n"))
                current = None
        elif current is not None:
            current.append(line)
        elif line.strip():
            before = line.strip()
    return blocks


# --- a directory tree with one of everything a copy must keep (exclude, fstree) ----------------------------

def make_tree(d):
    """A tree with a nested directory, an empty one, a 5000-byte file with mode 600, a symlink, a dangling symlink and a hard link."""
    os.makedirs(os.path.join(d, "deep", "er"))
    os.makedirs(os.path.join(d, "empty"))
    for rel, data in (("a.txt", "hello"), ("deep/b.bin", "x" * 5000), ("deep/er/c", "c")):
        with open(os.path.join(d, rel), "w") as fh:
            fh.write(data)
    os.chmod(os.path.join(d, "deep", "b.bin"), 0o600)
    os.symlink("a.txt", os.path.join(d, "link"))
    os.symlink("/nonexistent", os.path.join(d, "dangling"))
    os.link(os.path.join(d, "a.txt"), os.path.join(d, "hard"))
    os.utime(os.path.join(d, "a.txt"), ns=(5, 1600000000123456789))


# --- lsblk -J output (what `blockdev` reads) ---------------------------------------------------------------

GIB = 1 << 30


def node(path, type_="part", size=1000 * GIB, model=None, fstype=None, label=None, uuid=None, mounts=(), children=()):
    n = {"name": path.rsplit("/", 1)[-1], "path": path, "size": size, "model": model, "fstype": fstype, "label": label,
         "uuid": uuid, "mountpoints": list(mounts) or [None], "type": type_, "tran": "usb"}
    if children:
        n["children"] = list(children)
    return n


def lsblk_out(*nodes):
    return json.dumps({"blockdevices": list(nodes)})


# --- a capture bundle as `capture` writes it (spec E.2), for the restore -------------------------------

BUNDLE_REQUIRED = ("image.json", "kargs.txt", "machine.json", "etc-diff.txt", "etc.tar", "subvolumes.json",
                   "usr-lib-passwd", "usr-lib-group", "etc-passwd", "etc-group")


def _bytes(data):
    return data if isinstance(data, bytes) else data.encode()


def etc_tar(entries):
    """A tar of /etc as `etc.tar` holds it (members `etc/<path>`): {path: text, or None for a directory}."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for path in sorted(entries):
            info = tarfile.TarInfo("etc/" + path)
            info.mtime, info.uid, info.gid = 0, os.getuid(), os.getgid()
            if entries[path] is None:
                info.type, info.mode = tarfile.DIRTYPE, 0o755
                tar.addfile(info)
            else:
                data = _bytes(entries[path])
                info.size, info.mode = len(data), 0o644
                tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def write_bundle(world, home_snapshot, files, manifest_override=None):
    """`files` ({name: text or bytes}) into `<home_snapshot>/.atom-restore/capture/` with a manifest listing them (E.2)."""
    directory = home_snapshot + "/.atom-restore/capture"
    # format 2 always holds these two (E.2): empty unless the test gives its own
    files = dict({"differences.json": '{"rules": []}', "usr-etc-sums.json": "{}"}, **files)
    for name, data in files.items():
        world.put(directory + "/" + name, data)
    manifest = {"format": 2, "atom-restore_version": "test", "created": "2026-11-20T12:00:00Z", "hostname": "h",
                "warnings": [],
                "files": {n: {"size": len(_bytes(d)), "sha256": hashlib.sha256(_bytes(d)).hexdigest()}
                          for n, d in files.items()}}
    manifest.update(manifest_override or {})
    world.put(directory + "/manifest.json", json.dumps(manifest))
    return directory
