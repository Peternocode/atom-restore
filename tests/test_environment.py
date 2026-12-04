"""tools/environment.py: what the program needs of a system, derived from the code and from the first line of the files
it carries, against the record of each system (spec E.5, ADR-0091). The expected values of the reader come from the
small modules of this test; those of the systems from their records, made in the VM."""
import json
import os
import shutil
import subprocess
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
                    tool = built_file(argv0)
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
                             sorted([("m:4", "atom-restore"), ("m:8", "atom-restore"), ("m:10", None)], key=str))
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

    def test_the_kind_of_a_file_says_what_runs_it(self):
        directory = tempfile.mkdtemp()
        try:
            for name, text in (("s", "#!/usr/bin/env python3\nx\n"), ("p", "#!/usr/bin/perl -w\nx\n"), ("t", "plain\n")):
                with open(os.path.join(directory, name), "w") as fh:
                    fh.write(text)
            self.assertEqual(environment.language_of(*environment.file_kind(os.path.join(directory, "s"))), "python3")
            self.assertEqual(environment.language_of(*environment.file_kind(os.path.join(directory, "p"))), "perl")
            self.assertEqual(environment.file_kind(os.path.join(directory, "t")), ("unknown", None))
            self.assertIsNone(environment.language_of("unknown", None))
        finally:
            shutil.rmtree(directory)

    def test_an_elf_file_names_its_machine_and_its_loader(self):
        python = os.path.realpath(sys.executable)  # an ELF file on every system that runs this test
        kind, info = environment.file_kind(python)
        self.assertEqual((kind, environment.language_of(kind, info)), ("elf", "elf"))
        self.assertEqual(info["machine"], os.uname().machine)
        self.assertTrue(info["loader"].startswith("/"), info)

    def test_the_modules_of_a_python_file_and_which_it_goes_on_without(self):
        directory = tempfile.mkdtemp()
        try:
            path = os.path.join(directory, "app.zip")
            import zipfile
            with zipfile.ZipFile(path, "w") as z:
                z.writestr("__main__.py", "import own.cli\n")
                z.writestr("own/cli.py", textwrap.dedent('''
                    import os.path, json
                    from typing import List
                    from . import other
                    try:
                        import tomllib
                    except ImportError:
                        tomllib = None
                    '''))
            self.assertEqual(environment.python_modules(path),
                             {"os": True, "json": True, "typing": True, "tomllib": False})
        finally:
            shutil.rmtree(directory)

    def test_the_modules_of_a_perl_script_and_which_it_goes_on_without(self):
        directory = tempfile.mkdtemp()
        try:
            path = os.path.join(directory, "s")
            with open(path, "w") as fh:
                fh.write(textwrap.dedent('''\
                    #!/usr/bin/perl
                    use strict;
                    use warnings FATAL => qw( all );
                    use 5.010;
                    use Time::Local qw( timelocal );
                    # use Not::This;
                    if(eval_quiet { require IO::AIO; }) { }
                    my $x = "use Not::Code either";
                    '''))
            self.assertEqual(environment.perl_modules(path),
                             {"strict": True, "warnings": True, "Time::Local": True, "IO::AIO": False})
        finally:
            shutil.rmtree(directory)

    def test_a_module_is_asked_of_the_system_through_its_language(self):
        wanted = ["sh", "/no/such/path", "python3(json)", "python3(no_such_module_here)"]
        if shutil.which("perl"):
            wanted += ["perl(strict)", "perl(No::Such::Module)"]
        out = subprocess.run(["sh", "-c", environment.probe_script(wanted)], capture_output=True, text=True).stdout
        got = environment.parse_probe(out)
        self.assertEqual(sorted(got), sorted(wanted))
        self.assertEqual(sorted(k for k, v in got.items() if v), sorted(k for k in wanted if "no" not in k.lower()))

    def test_a_version_is_asked_of_each_language_that_has_a_way(self):
        out = subprocess.run(["sh", "-c", environment.versions_script()], capture_output=True, text=True).stdout
        got = environment.parse_probe(out)
        self.assertEqual(sorted(got), sorted(n for n, r in environment.load_languages().items() if r["version"]))
        self.assertEqual(environment.version_tuple(got["python3"]), sys.version_info[:3])

    def test_a_version_is_read_as_numbers(self):
        self.assertEqual(environment.version_tuple("v5.42.3"), (5, 42, 3))
        self.assertEqual(environment.version_tuple("3.9"), (3, 9))
        self.assertIsNone(environment.version_tuple(None))
        self.assertLess(environment.version_tuple("3.9"), environment.version_tuple("3.14.2"))

    def test_the_probe_reads_what_is_there_and_what_is_not(self):
        self.assertEqual(environment.parse_probe("btrfs\t/usr/bin/btrfs\n/usr/bin/perl\t\n"),
                         {"btrfs": "/usr/bin/btrfs", "/usr/bin/perl": None})


class ScriptsInFStrings(helpers.TestCase):
    def test_the_commands_of_the_recipe_of_the_manifest_are_needs(self):
        """E.5, ADR-0088: the recipe is an f-string (it names the program); its commands are needed all the same."""
        needed = environment.needs()[0]
        self.assertEqual([n for n in ("find", "getfattr", "sha256sum", "sort", "xargs") if n not in needed], [])


class Deprecations(helpers.TestCase):
    def test_a_deprecation_the_program_runs_into_fails_the_test(self):
        program = {"__name__": "smartsnap.example"}
        with self.assertRaises(DeprecationWarning):
            exec("import warnings\nwarnings.warn('removed in a later Python', DeprecationWarning)", program)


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
        self.assertEqual(sorted(environment.carried()), ["atom-restore", "btrbk"])

    def test_every_language_of_the_program_has_its_row_and_every_row_is_one(self):
        derived = environment.languages()
        self.assertNotIn(None, derived, "a carried file of a kind nothing here knows how to run: %s" % derived.get(None))
        self.assertEqual(sorted(derived), sorted(environment.load_languages()),
                         "a row of spec/data/languages.json per language the program is run by (ADR-0092)")

    def test_every_row_of_a_language_says_how_and_why(self):
        for name, row in environment.load_languages().items():
            with self.subTest(language=name):
                self.assertTrue(row["minimum_from"])
                self.assertTrue(row["version"] is None or isinstance(row["version"], list))
                self.assertIn(row["modules"], (None, "python", "perl"))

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
                module = environment.split_module_need(need)
                if module and not record.get("versions", {}).get(module[0]):
                    continue  # the language itself is not there: that is the need of its interpreter
                with self.subTest(system=name, need=need):
                    if not record["present"].get(need):
                        self.assertIn((name, need), self.known, "%s lacks %s, needed by %s (%s)"
                                      % (name, need, ", ".join(self.wanted[need]), record["system"]))

    def test_every_record_has_asked_the_version_of_every_language(self):
        asked = sorted(n for n, r in environment.load_languages().items() if r["version"])
        for name, record in self.records.items():
            with self.subTest(system=name):
                self.assertEqual(sorted(record.get("versions", {})), asked,
                                 "record it again: python3 tools/environment.py record %s" % name)

    def test_every_language_on_a_system_is_of_the_stated_minimum_or_a_known_reason(self):
        for name, record in self.records.items():
            for language, row in environment.load_languages().items():
                version = environment.version_tuple(record.get("versions", {}).get(language))
                if version is None or row["minimum"] is None:
                    continue  # no version to ask, or the language is not there (a need of its own)
                with self.subTest(system=name, language=language):
                    need = "%s >= %s" % (language, row["minimum"])
                    if version < environment.version_tuple(row["minimum"]):
                        self.assertIn((name, need), self.known, "%s has %s %s, the program states %s (%s)"
                                      % (name, language, record["versions"][language], need, row["minimum_from"]))

    def test_every_known_row_is_still_so(self):
        for (name, need), row in self.known.items():
            with self.subTest(system=name, need=need):
                self.assertTrue(row["reason"] and row["decided_by"])
                self.assertIn(name, self.records)
                language, is_version, minimum = need.partition(" >= ")
                if is_version:
                    has = environment.version_tuple(self.records[name].get("versions", {}).get(language))
                    self.assertTrue(has and has < environment.version_tuple(minimum),
                                    "the system has the version now, or not the language: remove the row")
                    continue
                self.assertIn(need, environment.required(self.wanted), "the program no longer needs it: remove the row")
                self.assertFalse(self.records[name]["present"].get(need), "the system has it now: remove the row")
