import datetime
import os
import tempfile
import unittest

from helpers import fixture, FakeRunner, FIXED_NOW
from smartsnap import config, context, errors, preflight

GOOD_FINDMNT = '{"filesystems":[{"target":"/var/mnt/btr_pool","source":"/dev/x","fstype":"btrfs","options":"rw,subvolid=5,subvol=/"}]}'


def make_ctx(tmp, runner, euid=0, ostree=True, fstab=None):
    host = context.Host(tmp)
    os.makedirs(os.path.join(tmp, "run"), exist_ok=True)
    os.makedirs(os.path.join(tmp, "etc"), exist_ok=True)
    if ostree:
        open(os.path.join(tmp, "run", "ostree-booted"), "w").close()
    with open(os.path.join(tmp, "etc", "fstab"), "w") as fh:
        fh.write(fixture("fstab") if fstab is None else fstab)
    return context.Context(runner, host, config.Config(), euid, {}, lambda: FIXED_NOW, "testhost")


def good_rules():
    return [
        (["btrfs", "subvolume", "list"], 0, fixture("btrfs-subvolume-list.txt"), ""),
        (["findmnt"], 0, GOOD_FINDMNT, ""),
        (["btrbk", "--version"], 0, "btrbk command line client, version 0.32.7\n", ""),
    ]


class PreflightTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def failures(self, ctx):
        return [r.name for r in preflight.run_preflight(ctx) if not r.ok]

    def test_all_good(self):
        ctx = make_ctx(self.tmp, FakeRunner(good_rules()))
        self.assertEqual(self.failures(ctx), [])
        preflight.require_preflight(ctx)

    def test_not_root_does_not_run_btrfs(self):
        r = FakeRunner(good_rules())
        ctx = make_ctx(self.tmp, r, euid=1000)
        fails = self.failures(ctx)
        self.assertEqual(len(fails), 2)  # root, and layout which needs root
        self.assertFalse([c for c, _ in r.calls if c[:2] == ["btrfs", "subvolume"]])
        with self.assertRaises(errors.PreconditionError) as cm:
            preflight.require_preflight(ctx)
        self.assertEqual(cm.exception.exit_code, 3)

    def test_not_ostree(self):
        self.assertIn("ostree/bootc system", self.failures(make_ctx(self.tmp, FakeRunner(good_rules()), ostree=False)))

    def test_missing_top_level_subvolume(self):
        rules = [(["btrfs", "subvolume", "list"], 0, "ID 256 gen 1 top level 5 path root\nID 257 gen 1 top level 5 path home\n", "")] + good_rules()[1:]
        fails = self.failures(make_ctx(self.tmp, FakeRunner(rules)))
        self.assertEqual(len(fails), 1)
        self.assertTrue(fails[0].startswith("btrfs top-level"))

    def test_nested_does_not_count_as_top_level(self):
        text = "ID 256 gen 1 top level 5 path root\nID 257 gen 1 top level 5 path home\nID 9 gen 1 top level 257 path home/var\n"
        rules = [(["btrfs", "subvolume", "list"], 0, text, "")] + good_rules()[1:]
        self.assertEqual(len(self.failures(make_ctx(self.tmp, FakeRunner(rules)))), 1)

    def test_fstab_without_subvol_lines(self):
        ctx = make_ctx(self.tmp, FakeRunner(good_rules()), fstab="UUID=a / btrfs defaults 0 0\n")
        self.assertIn("fstab mounts subvolumes by name", self.failures(ctx))

    def test_pool_not_mounted(self):
        rules = good_rules()
        rules[1] = (["findmnt"], 1, "", "")
        self.assertEqual(len(self.failures(make_ctx(self.tmp, FakeRunner(rules)))), 1)

    def test_pool_mounted_but_not_top_level(self):
        rules = good_rules()
        rules[1] = (["findmnt"], 0, GOOD_FINDMNT.replace("subvolid=5", "subvolid=257"), "")
        self.assertEqual(len(self.failures(make_ctx(self.tmp, FakeRunner(rules)))), 1)

    def test_btrbk_too_old(self):
        rules = good_rules()
        rules[2] = (["btrbk", "--version"], 0, "btrbk command line client, version 0.31.3\n", "")
        self.assertEqual(len(self.failures(make_ctx(self.tmp, FakeRunner(rules)))), 1)

    def test_btrbk_newer_major_ok(self):
        rules = good_rules()
        rules[2] = (["btrbk", "--version"], 0, "btrbk command line client, version 0.40.0\n", "")
        self.assertEqual(self.failures(make_ctx(self.tmp, FakeRunner(rules))), [])

    def test_btrbk_missing(self):
        class Missing(FakeRunner):
            def run(self, argv, **kw):
                if argv[0] == "btrbk":
                    raise errors.Failure("command not found: btrbk")
                return super().run(argv, **kw)
        fails = self.failures(make_ctx(self.tmp, Missing(good_rules())))
        self.assertEqual(len(fails), 1)

    def test_a_crashing_check_is_reported_not_raised(self):
        rules = good_rules()
        rules[0] = (["btrfs", "subvolume", "list"], 0, "garbage\n", "")
        fails = self.failures(make_ctx(self.tmp, FakeRunner(rules)))
        self.assertEqual(len(fails), 1)


if __name__ == "__main__":
    unittest.main()
