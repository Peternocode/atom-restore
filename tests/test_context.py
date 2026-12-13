import os
import tempfile
import unittest
from unittest import mock

import helpers
from helpers import FakeRunner, TestCase
from smartsnap import config, context, errors


class HostTests(TestCase):
    def test_read_text_missing_is_none(self):
        self.assertIsNone(context.Host("/").read_text("/nonexistent/file"))

    def test_permission_denied(self):
        if os.geteuid() == 0:
            self.skipTest("root can read everything")
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "secret")
            with open(p, "w") as fh:
                fh.write("x")
            os.chmod(p, 0)
            h = context.Host("/")
            with self.assertRaises(errors.Failure):
                h.read_text(p)
            self.assertIsNone(h.read_text(p, soft=True))

class FsUsageTests(helpers.World):
    def test_used_and_free_bytes_of_the_file_system_at_a_path_of_the_system(self):
        self.mkdir("/run/atom-restore/target")
        usage = context.fs_usage(self.make_ctx(FakeRunner([])), "/run/atom-restore/target")
        self.assertEqual(sorted(usage), ["free_bytes", "used_bytes"])
        self.assertGreater(usage["free_bytes"], 0)
        self.assertGreaterEqual(usage["used_bytes"], 0)

    def test_nothing_when_the_path_cannot_be_read(self):
        self.assertEqual(context.fs_usage(self.make_ctx(FakeRunner([])), "/nowhere"), {})

    def test_the_pool_keeps_its_figures_under_its_own_names(self):
        self.mkdir(helpers.POOL)
        usage = context.pool_usage(self.make_ctx(FakeRunner([]), config.Config()))
        self.assertEqual(sorted(usage), ["pool_free_bytes", "pool_used_bytes"])


GIB = 1 << 30


class ShortageTests(helpers.World):
    """ADR-0129: a need against the free space, with a reserve of 1 GiB that stays free."""

    def test_a_need_that_fits_with_the_reserve_left_is_no_shortage(self):
        self.assertIsNone(context.short_text("x", 4 * GIB, 5 * GIB + 1, "the pool"))
        self.assertIsNone(context.short_text("x", 5 * GIB, 6 * GIB, "the pool"))

    def test_a_need_above_the_free_space_is_named_with_both_numbers(self):
        self.assertEqual(context.short_text("the backup's var", 6 * GIB, 5 * GIB, "the pool"),
                         "the backup's var needs 6.0 GiB and the pool has 5.0 GiB free")

    def test_a_need_that_fits_only_without_the_reserve_says_so(self):
        self.assertEqual(context.short_text("home", 5 * GIB, 5 * GIB + 10, "the pool"),
                         "home needs 5.0 GiB and the pool has 5.0 GiB free (1.0 GiB of it is kept in reserve)")

    def test_an_unknown_number_is_no_shortage(self):
        self.assertIsNone(context.short_text("x", None, 1, "the pool"))
        self.assertIsNone(context.short_text("x", 10 * GIB, None, "the pool"))

    def test_the_free_space_is_that_of_the_path_and_what_will_be_freed_counts(self):
        ctx = self.make_ctx(FakeRunner([]))
        with mock.patch.object(context, "fs_usage", return_value={"free_bytes": 5 * GIB}) as usage:
            self.assertIn("needs 7.0 GiB", context.shortage(ctx, "/p", "x", 7 * GIB, "the pool"))
            self.assertIsNone(context.shortage(ctx, "/p", "x", 7 * GIB, "the pool", regained=3 * GIB))
        self.assertEqual([c.args[1] for c in usage.call_args_list], ["/p", "/p"])
        with mock.patch.object(context, "fs_usage", return_value={}):
            self.assertIsNone(context.shortage(ctx, "/p", "x", 7 * GIB, "the pool"))  # unreadable: told when it fails


class TreeBytesTests(helpers.World):
    def test_the_size_that_du_names_or_none(self):
        for answer, expected in (("4096\t/p\n", 4096), ("0\t/p\n", 0), ("", None), ("du: cannot read\n", None)):
            runner = FakeRunner([(["du", "-sb", "/p"], 0, answer, "")])
            self.assertEqual(context.tree_bytes(self.make_ctx(runner), "/p", "measuring"), expected, answer)


class UnitEnabledTests(helpers.World):
    def ask(self, rule=None, missing=()):
        runner = FakeRunner([(["systemctl", "is-enabled"], *rule)] if rule else [], missing=missing)
        return context.unit_enabled(self.make_ctx(runner), "x.timer"), runner

    def test_the_answer_of_systemd_when_the_unit_is_enabled(self):
        for answer in ("enabled", "enabled-runtime"):
            state, runner = self.ask((0, answer + "\n", ""))
            self.assertEqual(state, answer)
            self.assertEqual(runner.calls, [(["systemctl", "is-enabled", "x.timer"], False)])  # a question, not a change

    def test_empty_when_it_is_not_enabled(self):
        for rule in ((1, "disabled\n", ""), (4, "", "not found"), (0, "static\n", ""), (0, "masked\n", "")):
            self.assertEqual(self.ask(rule)[0], "", rule)

    def test_none_when_there_is_no_systemctl_to_ask(self):
        self.assertIsNone(self.ask(missing=["systemctl"])[0])


if __name__ == "__main__":
    unittest.main()


class MvExchangeTests(helpers.TestCase):
    def test_the_option_is_looked_for_in_the_help_of_mv(self):
        help_with = helpers.FakeRunner([(["mv", "--help"], 0, "  -T\n      --exchange  swap\n", "")])
        help_without = helpers.FakeRunner([(["mv", "--help"], 0, "  -T  no target directory\n", "")])
        broken = helpers.FakeRunner([(["mv", "--help"], 1, "", "boom")])
        self.assertEqual([context.mv_has_exchange(r) for r in (help_with, help_without, broken)], [True, False, False])
        self.assertEqual(help_with.calls, [(["mv", "--help"], False)])  # asking changes nothing


class SubvolumeShowTests(helpers.TestCase):
    def test_info_is_none_for_a_plain_directory(self):
        runner = helpers.FakeRunner([(["btrfs", "subvolume", "show", "/x"], 1, "", "ERROR: Not a Btrfs subvolume")])
        self.assertIsNone(context.subvolume_info(runner, "/x"))


class SystemDeviceTests(helpers.TestCase):
    """E.21: the device and the btrfs UUID are read at /sysroot, because / is composefs."""
    SYSROOT = ["findmnt", "-n", "-o", "SOURCE,UUID", "--nofsroot", "/sysroot"]

    def test_the_recorded_answer(self):
        r = FakeRunner([(self.SYSROOT, 0, helpers.fixture("fresh-findmnt-sysroot.txt"), "")])
        self.assertEqual(context.system_device(r), ("/dev/mapper/luks-c9cd284e-09eb-4ba3-9c31-8cf1eee785c6",
                                                    "bc31db78-3db7-4263-a087-d4cf7aaa90d4"))

    def test_no_answer_is_a_failure(self):
        for rc, out in ((1, ""), (0, "composefs\n")):
            with self.assertRaises(errors.Failure):
                context.system_device(FakeRunner([(self.SYSROOT, rc, out, "")]))


class PoolFstabTests(helpers.World):
    """E.5: the pool's line is right only as `UUID=<btrfs uuid of the system>`."""
    UUID = "fb6940c7-716a-4e33-8975-a1384c9c7ae1"
    REST = " /var/mnt/btr_pool btrfs subvolid=5,nofail 0 0\n"

    def check(self, fstab):
        self.put("/etc/fstab", "UUID=%s /var btrfs subvol=var 0 0\n%s" % (self.UUID, fstab))
        return context.pool_fstab(self.make_ctx(FakeRunner([]), config.Config(pool=helpers.POOL)), self.UUID)

    def test_the_right_line_in_any_case(self):
        self.assertEqual(self.check("UUID=%s%s" % (self.UUID.upper(), self.REST)), (True, None))

    def test_missing(self):
        self.assertEqual(self.check(""), (False, None))

    def test_another_source_is_named(self):
        for spec in ("UUID=b9b80d18-072c-45b0-b7c7-df942d5f3c1b", "LABEL=pool", "/dev/mapper/luks-x"):
            self.assertEqual(self.check(spec + self.REST), (True, spec), spec)
