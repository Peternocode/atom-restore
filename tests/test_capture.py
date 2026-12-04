import hashlib
import json
import os
import stat
import tempfile
import unittest

import helpers
from helpers import FakeRunner, World, capture_rules as rules, fixture, recorded_ctx
from smartsnap import bundle, capture, errors, parsers, runner


class CollectTests(World):
    def collect(self, host_kw=None, ctx_kw=None, **over):
        runner = FakeRunner(rules(**over))
        ctx = recorded_ctx(self, runner, **(host_kw or {}), **(ctx_kw or {}))
        return capture.collect_bundle(ctx), runner

    def test_file_set(self):
        b, _ = self.collect()
        self.assertEqual(sorted(b.files), sorted([
            "etc.tar", "etc-diff.txt", "image.json", "kargs.txt", "machine.json",
            "usr-lib-passwd", "usr-lib-group", "etc-passwd", "etc-group",
            "flatpak-system.txt", "flatpak-user.txt", "subvolumes.json", "differences.json",
            "fstab", "crypttab", "manifest.json", "selinux-local.txt", "usr-etc-sums.json"]))

    def test_the_writer_writes_the_names_the_readers_read(self):
        """F3 of the review of M17: the names are the constants of `bundle`, which the readers of `restore system`
        use; a name written by the writer and unknown to the readers, or the other way round, fails here."""
        b, _ = self.collect()
        self.assertEqual(sorted(b.files), sorted(bundle.FILES))
        self.assertLessEqual(set(bundle.REQUIRED), set(bundle.FILES))

    def test_the_image_defaults_of_the_modified_entries_are_summed(self):
        """E.2 `usr-etc-sums.json`: for each `M` entry the image's default, as 7.6 compares it with the new image."""
        self.put("/usr/etc/chrony.conf", "server default\n")
        os.makedirs(self.path("/usr/etc/dir"))
        os.symlink("../usr/lib/os-release", self.path("/usr/etc/os-release"))
        got = capture.image_default_sums(recorded_ctx(self, helpers.FakeRunner([])),
                                         ["chrony.conf", "os-release", "dir", "absent"])
        self.assertEqual(got, {"chrony.conf": hashlib.sha256(b"server default\n").hexdigest(),
                               "os-release": "link:../usr/lib/os-release"})

    def test_only_read_only_commands(self):
        _, runner = self.collect()
        self.assertTrue(runner.calls)
        self.assertFalse([c for c, mutating in runner.calls if mutating])

    def test_tar_command(self):
        _, runner = self.collect()
        cmd = [c for c, _ in runner.calls if c[0] == "tar"][0]
        for flag in ("--numeric-owner", "--selinux", "--acls", "--xattrs", "--xattrs-include=*", "--exclude=etc/atom-restore/keys",
                     "--format=posix", "--sort=name", "--pax-option=delete=atime,delete=ctime"):
            self.assertIn(flag, cmd)
        self.assertEqual(cmd[-2:], ["-", "etc"])
        self.assertEqual(cmd[cmd.index("-C") + 1], self.root)

    def test_etc_tar_content_and_warning_on_exit_1(self):
        b, _ = self.collect(tar=(0, b"TARDATA", ""))
        self.assertEqual(b.files["etc.tar"], b"TARDATA")
        self.assertFalse([w for w in b.warnings if "tar" in w])
        b, _ = self.collect(tar=(1, b"TARDATA", "file changed"))
        self.assertTrue([w for w in b.warnings if "tar" in w])

    def test_tar_hard_failure(self):
        with self.assertRaises(errors.Failure):
            self.collect(tar=(2, b"", "Cannot open: Permission denied"))

    def test_image_json(self):
        b, _ = self.collect()
        img = json.loads(b.files["image.json"])
        self.assertEqual(img["version"], "44.20261012.1")
        self.assertEqual(parsers.image_name(img["reference"]), "ghcr.io/ublue-os/bazzite-nvidia-open")
        self.assertEqual(b.image, "ghcr.io/ublue-os/bazzite-nvidia-open")  # what the README of the disk names (E.22)

    def test_config_diff_stored_verbatim_and_validated(self):
        b, _ = self.collect()
        self.assertEqual(b.files["etc-diff.txt"].decode(), fixture("ostree-config-diff.txt"))
        with self.assertRaises(errors.ParseError):
            self.collect(diff=(0, "garbage line\n", ""))

    def test_machine_json(self):
        b, _ = self.collect()
        m = json.loads(b.files["machine.json"])
        self.assertEqual((m["sys_vendor"], m["board_name"], m["hostname"]), ("LENOVO", "LNVNB161216", "testhost"))
        self.assertEqual(m["bluetooth_adapters"], ["B4:0E:DE:96:17:65"])  # from directory names, mesh ignored
        self.assertEqual(m["user"], {"name": "pedro", "uid": 1000, "gid": 1000, "home": "/home/pedro"})
        self.assertIsNone(m["product_uuid"])
        self.assertTrue([w for w in b.warnings if "product_uuid" in w])

    def test_product_uuid_when_readable(self):
        b, _ = self.collect(host_kw={"product_uuid": True})
        self.assertEqual(json.loads(b.files["machine.json"])["product_uuid"], "AAAA-BBBB")

    def test_bluetooth_fallback_to_bluetoothctl(self):
        b, runner = self.collect(host_kw={"bluetooth_dir": False})
        self.assertEqual(json.loads(b.files["machine.json"])["bluetooth_adapters"], ["B4:0E:DE:96:17:65"])
        self.assertIn(["bluetoothctl", "list"], [c for c, _ in runner.calls])

    def test_subvolumes_json(self):
        b, _ = self.collect()
        sv = json.loads(b.files["subvolumes.json"])
        self.assertEqual([(e["subvolume"], e["path"], e["nocow"]) for e in sv], [
            ("home", "pedro/.cache", False),
            ("home", "pedro/.local/share/Steam/steamapps/common", True),
            ("var", "lib/machines", False),
        ])
        for e in sv:
            self.assertEqual((e["uid"], e["gid"]), (os.getuid(), os.getgid()))
            self.assertIsInstance(e["mode"], int)

    def test_the_list_of_differences_names_every_nested_subvolume(self):
        """E.23: after the rules of the program, a row per nested subvolume of subvolumes.json."""
        b, _ = self.collect()
        rules = json.loads(b.files["differences.json"])["rules"]
        self.assertEqual([(r["subvolume"], r["paths"]) for r in rules if r["what"] == "subvolume"], [
            ("home", ["pedro/.cache"]),
            ("home", ["pedro/.local/share/Steam/steamapps/common"]),
            ("var", ["lib/machines"]),
        ])
        self.assertIn("differences.json", json.loads(b.files["manifest.json"])["files"])

    def test_subvolumes_json_empty_on_the_real_layout(self):
        b, _ = self.collect(subvols=(0, fixture("btrfs-subvolume-list.txt"), ""))
        self.assertEqual(json.loads(b.files["subvolumes.json"]), [])

    def test_flatpak_lists(self):
        b, runner = self.collect()
        self.assertEqual(b.files["flatpak-system.txt"].decode(), fixture("flatpak-system.txt"))
        self.assertEqual(b.files["flatpak-user.txt"], b"")
        user_cmd = [c for c, _ in runner.calls if "--user" in c][0]
        self.assertEqual(user_cmd[:4], ["runuser", "-u", "pedro", "--"])  # root runs it as the user
        # ... with HOME set explicitly and the XDG overrides removed: a wrong HOME gives an empty list, exit 0
        self.assertEqual(user_cmd[4:], ["env", "-u", "XDG_DATA_HOME", "-u", "XDG_CONFIG_HOME", "HOME=/home/pedro",
                                        "flatpak", "list", "--user", "--app",
                                        "--columns=application,origin,branch"])

    def make_user_apps(self, *names):
        for n in names:
            os.makedirs(os.path.join(self.root, "home", "pedro", ".local", "share", "flatpak", "app", n), exist_ok=True)

    def test_empty_user_list_next_to_installed_apps_is_a_warning(self):
        self.make_user_apps("org.example.One", "org.example.Two")
        b, _ = self.collect()
        w = [w for w in b.warnings if "flatpak user list is empty" in w]
        self.assertEqual(len(w), 1)
        self.assertIn("2 application(s)", w[0])

    def test_no_warning_when_the_user_list_has_content(self):
        self.make_user_apps("org.example.One")
        b, _ = self.collect(**{"fp-user": (0, "org.example.One\tflathub\tstable\n", "")})
        self.assertFalse([w for w in b.warnings if "flatpak user list" in w])
        self.assertEqual(b.files["flatpak-user.txt"], b"org.example.One\tflathub\tstable\n")

    def test_no_warning_without_user_applications(self):
        b, _ = self.collect()
        self.assertFalse([w for w in b.warnings if "flatpak user list" in w])

    def test_flatpak_user_direct_when_not_root(self):
        _, runner = self.collect(ctx_kw={"euid": 1000})
        user_cmd = [c for c, _ in runner.calls if "--user" in c][0]
        self.assertEqual(user_cmd[0], "flatpak")

    def test_flatpak_failure_is_a_warning(self):
        b, _ = self.collect(**{"fp-user": (1, "", "no installation")})
        self.assertEqual(b.files["flatpak-user.txt"], b"")
        self.assertTrue([w for w in b.warnings if "flatpak user" in w])

    def test_missing_crypttab_is_a_warning(self):
        b, _ = self.collect(host_kw={"crypttab": False})
        self.assertNotIn("crypttab", b.files)
        self.assertTrue([w for w in b.warnings if "crypttab" in w])

    def test_manifest(self):
        b, _ = self.collect()
        m = json.loads(b.files["manifest.json"])
        self.assertEqual((m["format"], m["created"], m["hostname"]), (2, "2026-11-15T10:00:00Z", "testhost"))
        self.assertEqual(m["warnings"], b.warnings)
        self.assertNotIn("manifest.json", m["files"])
        import hashlib
        for name, info in m["files"].items():
            self.assertEqual(info["sha256"], hashlib.sha256(b.files[name]).hexdigest(), name)
            self.assertEqual(info["size"], len(b.files[name]))

    def test_user_from_sudo_user(self):
        runner = FakeRunner(rules())
        ctx = recorded_ctx(self, runner, user=None, environ={"SUDO_USER": "pedro"})
        self.assertEqual(json.loads(capture.collect_bundle(ctx).files["machine.json"])["user"]["uid"], 1000)

    def test_no_user_is_a_precondition_error(self):
        for environ in ({}, {"SUDO_USER": "root"}):
            ctx = recorded_ctx(self, FakeRunner(rules()), user=None, environ=environ)
            with self.assertRaises(errors.PreconditionError):
                capture.collect_bundle(ctx)

    def test_unknown_user(self):
        ctx = recorded_ctx(self, FakeRunner(rules()), user="nobody-here")
        with self.assertRaises(errors.Failure):
            capture.collect_bundle(ctx)

    def test_output_is_deterministic(self):
        a, _ = self.collect()
        b, _ = self.collect()
        self.assertEqual(a.files, b.files)


class RealTarTests(World):
    """Runs the real tar with the real command: the archive must be stable (spec 5.4, E.1)."""

    def setUp(self):
        super().setUp()
        for rel, data in (("etc/a.conf", "a"), ("etc/sub/b.conf", "b"), ("etc/atom-restore/keys/disk.key", "SECRET")):
            self.put(rel, data)
        os.symlink("a.conf", self.path("etc/link"))

    def archive(self):
        res = runner.Runner().run(capture.etc_tar_command(self.root), check=False, text=False)
        if res.returncode not in (0, 1):
            self.skipTest("tar here cannot use these options: %s" % res.stderr.decode(errors="replace")[:200])
        return res.stdout

    def test_same_bytes_twice(self):
        self.assertEqual(self.archive(), self.archive())

    def test_atime_and_ctime_do_not_matter(self):
        before = self.archive()
        p = os.path.join(self.root, "etc", "a.conf")
        os.utime(p, ns=(1000000000 * 10**9, os.stat(p).st_mtime_ns))  # atime only (ns: a float would move mtime)
        os.chmod(p, 0o600)
        os.chmod(p, 0o644)  # ctime only
        self.assertEqual(self.archive(), before)

    def test_real_changes_do_matter(self):
        before = self.archive()
        p = os.path.join(self.root, "etc", "a.conf")
        with open(p, "w") as fh:
            fh.write("X")  # same size, new content and mtime
        changed = self.archive()
        self.assertNotEqual(changed, before)
        os.utime(p, ns=(os.stat(p).st_atime_ns, 1100000000 * 10**9))  # mtime only
        self.assertNotEqual(self.archive(), changed)
        os.chmod(p, 0o600)  # mode
        self.assertNotEqual(self.archive(), changed)

    def test_no_atime_ctime_keywords(self):
        import re
        self.assertIsNone(re.search(rb"\d+ (atime|ctime)=", self.archive()))

    def test_keys_directory_is_excluded(self):
        data = self.archive()
        self.assertIn(b"etc/a.conf", data)
        self.assertNotIn(b"disk.key", data)
        self.assertNotIn(b"SECRET", data)

    def test_unchanged_etc_gives_an_unchanged_bundle(self):
        """The point of it all: two captures in a row write nothing the second time."""
        def bundle():
            files = {"etc.tar": self.archive()}
            import hashlib
            import json
            manifest = {"format": 1, "created": "x", "warnings": [],
                        "files": {n: {"size": len(b), "sha256": hashlib.sha256(b).hexdigest()} for n, b in files.items()}}
            files["manifest.json"] = json.dumps(manifest).encode()
            return capture.Bundle(files, [])
        with tempfile.TemporaryDirectory() as out:
            d = os.path.join(out, ".atom-restore", "capture")
            self.assertTrue(capture.write_bundle(bundle(), d))
            b = os.path.join(self.root, "etc", "sub", "b.conf")
            os.utime(b, ns=(10**9, os.stat(b).st_mtime_ns))  # somebody read the file: atime and ctime move
            self.assertFalse(capture.write_bundle(bundle(), d))


class WriteBundleTests(World):
    def setUp(self):
        super().setUp()
        self.dir = self.path(".atom-restore/capture")

    def mode(self, p):
        return stat.S_IMODE(os.stat(p).st_mode)

    def test_write_permissions(self):
        capture.write_bundle(capture.Bundle({"a": b"1", "b": b"2"}, []), self.dir)
        self.assertEqual(sorted(os.listdir(self.dir)), ["a", "b"])
        self.assertEqual(self.mode(self.dir), 0o700)
        self.assertEqual(self.mode(os.path.dirname(self.dir)), 0o700)
        self.assertEqual(self.mode(os.path.join(self.dir, "a")), 0o600)

    def test_an_unchanged_file_is_a_hard_link_to_the_old_one(self):
        """E.8, E.23: the sizes of differences.json change with every capture; etc.tar must not be written again."""
        def manifest(files):
            return json.dumps({"files": {n: {"sha256": hashlib.sha256(d).hexdigest()} for n, d in files.items()}}).encode()

        first = {"etc.tar": b"T" * 4096, "differences.json": b"1"}
        capture.write_bundle(capture.Bundle(dict(first, **{"manifest.json": manifest(first)}), []), self.dir)
        before = os.stat(os.path.join(self.dir, "etc.tar")).st_ino
        second = {"etc.tar": b"T" * 4096, "differences.json": b"2"}
        self.assertTrue(capture.write_bundle(capture.Bundle(dict(second, **{"manifest.json": manifest(second)}), []), self.dir))
        self.assertEqual(os.stat(os.path.join(self.dir, "etc.tar")).st_ino, before)
        with open(os.path.join(self.dir, "differences.json"), "rb") as fh:
            self.assertEqual(fh.read(), b"2")

    def test_existing_parent_is_never_chmodded(self):
        # Regression: capture --bundle-dir /tmp/x once set /tmp to mode 0700.
        parent = os.path.join(self.root, "shared")
        os.mkdir(parent)
        os.chmod(parent, 0o1777)
        capture.write_bundle(capture.Bundle({"a": b"1"}, []), os.path.join(parent, "capture"))
        self.assertEqual(self.mode(parent), 0o1777)
        self.assertEqual(self.mode(os.path.join(parent, "capture")), 0o700)  # the bundle itself stays private

    def test_replaces_old_content_completely(self):
        capture.write_bundle(capture.Bundle({"old": b"1"}, []), self.dir)
        capture.write_bundle(capture.Bundle({"new": b"2"}, []), self.dir)
        self.assertEqual(os.listdir(self.dir), ["new"])
        self.assertEqual(sorted(os.listdir(os.path.dirname(self.dir))), ["capture"])  # no .new/.old left

    def test_stale_leftovers_are_cleaned(self):
        os.makedirs(self.dir + ".new")
        open(os.path.join(self.dir + ".new", "junk"), "w").close()
        os.makedirs(self.dir + ".old")
        capture.write_bundle(capture.Bundle({"a": b"1"}, []), self.dir)
        self.assertEqual(sorted(os.listdir(os.path.dirname(self.dir))), ["capture"])

    def test_refuses_symlink_leftover(self):
        os.makedirs(os.path.dirname(self.dir))
        os.symlink("/", self.dir + ".new")
        with self.assertRaises(errors.Failure):
            capture.write_bundle(capture.Bundle({"a": b"1"}, []), self.dir)

    def test_failure_keeps_old_bundle(self):
        capture.write_bundle(capture.Bundle({"keep": b"1"}, []), self.dir)
        with self.assertRaises(OSError):
            capture.write_bundle(capture.Bundle({"bad/name": b"2"}, []), self.dir)  # open() fails: no such directory
        self.assertEqual(os.listdir(self.dir), ["keep"])

    def test_dry_run_writes_nothing(self):
        capture.write_bundle(capture.Bundle({"a": b"1"}, []), self.dir, dry_run=True)
        self.assertFalse(os.path.exists(os.path.dirname(self.dir)))


class UnchangedBundleTests(helpers.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = os.path.join(self._tmp.name, ".atom-restore", "capture")

    def tearDown(self):
        self._tmp.cleanup()

    def bundle(self, created="t1", **files):
        import json
        import hashlib
        files = {k: v for k, v in files.items()}
        manifest = {"format": 1, "created": created, "warnings": [],
                    "files": {n: {"size": len(b), "sha256": hashlib.sha256(b).hexdigest()} for n, b in files.items()}}
        files["manifest.json"] = (json.dumps(manifest) + "\n").encode()
        return capture.Bundle(files, [])

    def inode(self, name):
        return os.stat(os.path.join(self.dir, name)).st_ino

    def test_identical_content_is_not_rewritten(self):
        self.assertTrue(capture.write_bundle(self.bundle(a=b"1", b=b"2"), self.dir))
        before = (self.inode("a"), self.inode("manifest.json"))
        self.assertFalse(capture.write_bundle(self.bundle(created="t2", a=b"1", b=b"2"), self.dir))  # only the timestamp differs
        self.assertEqual((self.inode("a"), self.inode("manifest.json")), before)

    def test_changed_content_is_written(self):
        capture.write_bundle(self.bundle(a=b"1"), self.dir)
        self.assertTrue(capture.write_bundle(self.bundle(a=b"2"), self.dir))
        with open(os.path.join(self.dir, "a"), "rb") as fh:
            self.assertEqual(fh.read(), b"2")

    def test_added_file_is_written(self):
        capture.write_bundle(self.bundle(a=b"1"), self.dir)
        self.assertTrue(capture.write_bundle(self.bundle(a=b"1", b=b"2"), self.dir))

    def test_damaged_bundle_is_rewritten(self):
        capture.write_bundle(self.bundle(a=b"1"), self.dir)
        os.remove(os.path.join(self.dir, "a"))
        self.assertTrue(capture.write_bundle(self.bundle(a=b"1"), self.dir))
        self.assertTrue(os.path.exists(os.path.join(self.dir, "a")))

    def test_truncated_file_is_rewritten(self):
        capture.write_bundle(self.bundle(a=b"12345"), self.dir)
        with open(os.path.join(self.dir, "a"), "wb") as fh:
            fh.write(b"1")
        self.assertTrue(capture.write_bundle(self.bundle(a=b"12345"), self.dir))

    def test_unreadable_manifest_means_write(self):
        capture.write_bundle(self.bundle(a=b"1"), self.dir)
        with open(os.path.join(self.dir, "manifest.json"), "w") as fh:
            fh.write("not json")
        self.assertTrue(capture.write_bundle(self.bundle(a=b"1"), self.dir))

    def test_dry_run_reports_would_write(self):
        self.assertTrue(capture.write_bundle(self.bundle(a=b"1"), self.dir, dry_run=True))
        self.assertFalse(os.path.exists(self.dir))

if __name__ == "__main__":
    unittest.main()
