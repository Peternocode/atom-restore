"""tools/environment.py: what the program needs of a system, derived from the code and from the first line of the files
it carries, against the record of each system (spec E.5, ADR-0091). The expected values of the reader come from the
small modules of this test; those of the systems from their records, made in the VM."""
import json
import os
import shutil
import sys
import tempfile
import textwrap

import helpers

sys.path.insert(0, os.path.join(helpers.ROOT, "tools"))
import environment  # noqa: E402

KNOWN = os.path.join(helpers.SPEC_DIR, "data", "environment.json")


def resolve(**modules):
    """The resolver over a package of the given modules ({name: source})."""
    package = tempfile.mkdtemp()
    try:
        for name, text in modules.items():
            with open(os.path.join(package, name + ".py"), "w", encoding="utf-8") as fh:
                fh.write(textwrap.dedent(text))
        return environment.Resolver(package).run()
    finally:
        shutil.rmtree(package)


class Reader(helpers.TestCase):
    def test_a_command_is_followed_through_what_builds_it(self):
        r = resolve(m='''
            REPORT = (("units", ["systemctl", "--failed"]), ("images", ["rpm-ostree", "status"]))
            def tar_command(root):
                return ["tar", "-C", root, "-c", "."]
            def steps():
                s = {}
                s["copy"] = ["cp", "-a"]
                s["sync"] = ["sync"]
                return s
            def soft(ctx, cmd):
                ctx.runner.run(cmd)
            def f(ctx, paths):
                ctx.runner.run(["restorecon", "-R"] + paths)
                argv = ["mkdir", "-p"]
                ctx.runner.run(argv)
                ctx.runner.run(tar_command("/"))
                for title, argv2 in REPORT:
                    ctx.runner.run(argv2)
                plan = steps()
                ctx.runner.run(plan["copy"])
                soft(ctx, ["umount", "/x"])
                ctx.runner.pipe(["btrfs", "send"], ["btrfs", "receive"])
            ''')
        self.assertEqual(r.unresolved, [])
        self.assertEqual(sorted(r.needs), ["btrfs", "cp", "mkdir", "restorecon", "rpm-ostree", "sync", "systemctl",
                                           "tar", "umount"])

    def test_a_command_it_cannot_follow_is_a_site_of_its_own(self):
        r = resolve(m='''
            def f(ctx, words):
                ctx.runner.run(words.split())
            ''')
        self.assertEqual(r.needs, {})
        self.assertEqual(len(r.unresolved), 1)
        self.assertIn("m:3 words.split()", r.unresolved[0])

    def test_the_commands_of_a_shell_script_are_needed_too(self):
        r = resolve(m='''
            SCRIPT = """set -eu
            cd "$1"
            find . -print0 | sort -z | xargs -0 -r sha256sum -- > "$2"  # the sums
            """
            def f(ctx):
                ctx.runner.run(["sh", "-c", SCRIPT, "sh"])
            ''')
        self.assertEqual(sorted(r.needs), ["find", "sh", "sha256sum", "sort", "xargs"])

    def test_a_command_the_program_goes_on_without_is_optional(self):
        r = resolve(m='''
            class Failure(Exception):
                pass
            def a(ctx):
                try:
                    ctx.runner.run(["snapper", "list-configs"])
                except Failure:
                    return None  # not installed
            def b(ctx):
                try:
                    ctx.runner.run(["mkfs.btrfs", "/dev/x"])
                except Failure as exc:
                    raise Failure("stage: %s" % exc)
            ''')
        self.assertEqual(sorted(r.needs), ["mkfs.btrfs", "snapper"])
        self.assertEqual(r.required, {"mkfs.btrfs"})

    def test_a_write_of_an_executable_file_names_the_file_it_carries(self):
        package = tempfile.mkdtemp()
        with open(os.path.join(package, "m.py"), "w", encoding="utf-8") as fh:
            fh.write(textwrap.dedent('''
                import os
                def install(ctx, src):
                    put(INSTALL_BIN, read(src), 0o755)
                def cont(ctx):
                    tool = running_tool()
                    with open(tool, "rb") as fh:
                        write(copy, fh.read(), 0o700)
                def other(ctx, data):
                    write("/usr/local/bin/new", data, 0o755)
                def not_files(ctx, d):
                    os.makedirs(d, mode=0o700, exist_ok=True)
                    os.chmod(d, 0o700)
                    os.mkdir(d, 0o755)
                    return os.stat(d).st_mode & 0o7777, 511
                '''))
        try:
            self.assertEqual(sorted(environment.executable_writes(package), key=str),
                             sorted([("m:4", "smartsnap"), ("m:8", "smartsnap"), ("m:10", None)], key=str))
        finally:
            shutil.rmtree(package)

    def test_the_first_line_names_the_interpreter(self):
        path = os.path.join(tempfile.mkdtemp(), "s")
        for line, words in (("#!/usr/bin/perl\n", ["/usr/bin/perl"]), ("#!/usr/bin/env python3\n", ["/usr/bin/env", "python3"]),
                            ("# a comment\n", [])):
            with open(path, "w") as fh:
                fh.write(line + "x\n")
            self.assertEqual(environment.interpreter(path), words, line)
        shutil.rmtree(os.path.dirname(path))

    def test_the_probe_reads_what_is_there_and_what_is_not(self):
        self.assertEqual(environment.parse_probe("btrfs\t/usr/bin/btrfs\n/usr/bin/perl\t\n"),
                         {"btrfs": "/usr/bin/btrfs", "/usr/bin/perl": None})


class Systems(helpers.TestCase):
    """Every recorded system has what the program needs, or a row of spec/data/environment.json says why not."""

    @classmethod
    def setUpClass(cls):
        cls.wanted, cls.unresolved, missing = environment.needs()
        if missing:
            raise helpers.unittest.SkipTest("not here to read the first line of: %s" % ", ".join(missing))
        cls.records = environment.load_records()
        with open(KNOWN, encoding="utf-8") as fh:
            cls.known = {(k["system"], k["lacks"]): k for k in json.load(fh)["known"]}

    def test_the_program_carries_itself_and_btrbk(self):
        self.assertEqual(sorted(environment.carried()), ["btrbk", "smartsnap"])

    def test_every_command_of_the_program_can_be_read_from_the_code(self):
        self.assertEqual(self.unresolved, [], "write the argv where the reader can follow it (E.5)")

    def test_there_are_records(self):
        self.assertIn("base", self.records)  # the Bazzite of the VM tests

    def test_every_record_has_asked_for_every_need(self):
        for name, record in self.records.items():
            with self.subTest(system=name):
                self.assertEqual(sorted(set(self.wanted) - set(record["present"])), [],
                                 "record it again: python3 tools/environment.py record %s" % name)

    def test_every_system_has_what_is_required_or_a_known_reason(self):
        for name, record in self.records.items():
            for need in environment.required(self.wanted):
                with self.subTest(system=name, need=need):
                    if not record["present"].get(need):
                        self.assertIn((name, need), self.known, "%s lacks %s, needed by %s (%s)"
                                      % (name, need, ", ".join(self.wanted[need]), record["system"]))

    def test_every_known_row_is_still_so(self):
        for (name, need), row in self.known.items():
            with self.subTest(system=name, need=need):
                self.assertTrue(row["reason"] and row["decided_by"])
                self.assertIn(name, self.records)
                self.assertIn(need, environment.required(self.wanted), "the program no longer needs it: remove the row")
                self.assertFalse(self.records[name]["present"].get(need), "the system has it now: remove the row")
