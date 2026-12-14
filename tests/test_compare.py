"""The whole difference (spec 7.8, ADR-0057, ADR-0071): every line under its rule, what the restore does with it, or
not explained; the summary folds directories as dust and `git diff --dirstat` do; the file holds every line.

The expected groups come from the table of 7.8 and the rules of E.23; the folding from the behaviour of its prior
art (ADR-0071): the largest first, a directory opened where its weight splits, a share below 3 % folded."""
import json
import os

import helpers
from fresh_system import RESTORE_DISK, RESTORE_HOME, RESTORE_STAMP, Fresh, RestoreWorld
from helpers import POOL
from smartsnap import bundle as bundlemod, compare, config, differences

VAR = RESTORE_DISK + "/bazzite_var/var." + RESTORE_STAMP


class Fold(helpers.TestCase):
    def test_a_directory_whose_weight_splits_is_opened_and_the_largest_comes_first(self):
        got = compare.fold([("lib/flatpak/a", 7000), ("lib/containers/b", 2000), ("lib/libvirt/c", 600), ("log/d", 400)])
        self.assertEqual(got, [("lib/flatpak", 1, 7000), ("lib/containers", 1, 2000), ("lib/libvirt", 1, 600),
                               ("log", 1, 400)])

    def test_a_dominant_child_does_not_replace_its_directory(self):
        """lib/flatpak, not lib/flatpak/app: its repo is below 3 %, so its weight does not split."""
        got = compare.fold([("lib/flatpak/app/a", 7000), ("lib/flatpak/repo/b", 100), ("lib/containers/x", 2900)])
        self.assertEqual([r[0] for r in got], ["lib/flatpak", "lib/containers"])

    def test_a_chain_of_one_directory_is_followed_but_never_down_to_its_files(self):
        self.assertEqual(compare.fold([("lib/one/two/f", 5), ("lib/one/two/g", 5)]), [("lib/one/two", 2, 10)])

    def test_what_is_below_the_share_is_one_last_row_and_every_path_is_counted(self):
        entries = [("big/%d" % i, 1000) for i in range(5)] + [("small%d/x" % i, 1) for i in range(30)]
        got = compare.fold(entries)
        self.assertEqual(got[-1], ("… 30 more", 30, 30))
        self.assertEqual((sum(r[1] for r in got), sum(r[2] for r in got)), (35, 5030))
        self.assertLessEqual(len(got), compare.GROUP_ROWS + 1)

    def test_without_bytes_the_count_weighs(self):
        self.assertEqual(compare.fold([("a.conf", 0), ("b/x", 0), ("b/y", 0)]), [("b", 2, 0), ("a.conf", 1, 0)])


class LinesWorld(RestoreWorld):
    """The fresh system of the tests and one backup that differ in every way the table of 7.8 names."""
    OLD_DIFF = "M    a.conf\nA    b.conf\nM    both.conf\nD    gone.conf\nM    fstab\n"

    def setUp(self):
        super().setUp()
        self.backup(etc_diff=self.OLD_DIFF, etc_files={"a.conf": "old a\n", "b.conf": "old b\n", "both.conf": "old\n",
                                                       "default.conf": "old image\n", "fstab": "old fstab\n"})
        self.put("/etc/a.conf", "fresh a\n")
        self.put("/etc/both.conf", "fresh\n")
        self.put("/etc/gone.conf", "still here\n")
        self.put("/etc/default.conf", "new image\n")
        self.put("/etc/fresh-only.conf", "the installer's\n")
        self.put(VAR + "/lib/app/data", "the backup's\n")
        self.put(VAR + "/cache/c", "a cache\n")
        self.put("/var/lib/fresh/x", "fresh\n")
        self.put("/var/home/tester/Downloads/new.iso", "x" * 5000)
        self.runner = Fresh(self, pool_mounted=True)
        self.runner.fresh_diff = "M    both.conf\nA    fresh-only.conf\n"

    def ctx(self, runner=None):
        return self.make_ctx(runner or self.runner, config.Config(user="tester", pool=POOL))

    def lines(self, **kw):
        ctx = self.ctx()
        found = bundlemod.open_bundle(ctx, RESTORE_HOME)
        inputs = compare.Inputs(found, RESTORE_HOME, VAR, False, **kw)
        return {(x.what, x.path): x for x in compare.compute(ctx, inputs)}



class Lines(LinesWorld):
    """The groups of the table of 7.8."""

    def test_etc_by_the_old_and_the_new_config_diff(self):
        got = self.lines()
        self.assertEqual({p: got[("etc", p)].group for p in ("a.conf", "b.conf", "both.conf", "gone.conf",
                                                             "default.conf", "fresh-only.conf", "fstab")},
                         {"a.conf": compare.TAKEN, "b.conf": compare.TAKEN, "both.conf": "written by both systems",
                          "gone.conf": compare.DELETION, "default.conf": "the defaults of the image",
                          "fresh-only.conf": "changed by the new system only", "fstab": "install- or machine-bound"})
        self.assertEqual((got[("etc", "a.conf")].change, got[("etc", "a.conf")].attributes), (compare.DIFFERS, ["content"]))
        self.assertEqual(got[("etc", "b.conf")].change, compare.ONLY_BACKUP)

    def test_a_file_the_person_keeps_is_their_choice(self):
        self.assertEqual(self.lines(etc_kept={"a.conf"})[("etc", "a.conf")].group, compare.CHOSEN)

    def test_the_text_file_is_not_padded_to_the_longest_path_and_has_its_summary(self):
        lines = [compare.Line("var", "lib/" + "a" * 300, compare.DIFFERS, ["content"], compare.TAKEN, size=5),
                 compare.Line("var", "lib/b", compare.DIFFERS, ["content"], compare.TAKEN)]
        directory = POOL + "/.atom-restore-restore"
        text, _ = compare.write(self.ctx(), directory, lines, compare.BEFORE, {})
        self.assertLess(min(len(x) for x in self.read(text).splitlines()), 120)
        self.assertIn("var", self.read(directory + "/difference-before-summary.txt"))

    def test_a_version_the_person_declined_is_their_choice(self):
        """7.8: after the restore a version that differs is not explained, unless A3 was answered no."""
        ctx = self.ctx()
        found = bundlemod.open_bundle(ctx, RESTORE_HOME)
        other = dict(found.read_json("image.json"), version="1.0")
        with helpers.mock.patch.object(compare, "booted_deployment", return_value=other):
            groups = [compare.image_lines(ctx, found, compare.AFTER, kept)[0].group for kept in (False, True)]
        self.assertEqual(groups, [compare.NOT_EXPLAINED, compare.CHOSEN])

    def test_var_taken_set_aside_and_under_its_rule(self):
        got = self.lines()
        self.assertEqual(got[("var", "lib/app/data")].group, compare.TAKEN)
        self.assertEqual(got[("var", "lib/fresh/x")].group, compare.ASIDE)
        self.assertEqual(got[("var", "cache/c")].group, "caches and temporary files")
        self.assertEqual(got[("var", "lib/machines")].group, compare.OTHER_SUBVOLUME)
        self.assertFalse([k for k in got if k[0] == "var" and k[1].startswith("home")])  # the subvolume home
        self.assertEqual(self.lines(var_kept={"lib/fresh"})[("var", "lib/fresh/x")].group, compare.CHOSEN)

    def test_home_only_what_this_system_has_and_the_backup_does_not(self):
        got = self.lines()
        mine = {k[1]: x for k, x in got.items() if k[0] == "home"}
        self.assertEqual(mine["tester/Downloads"].group, compare.ASIDE)
        self.assertGreaterEqual(mine["tester/Downloads"].size, 5000)
        self.assertNotIn("tester/Downloads/new.iso", mine)  # under its directory, which is a line
        self.assertNotIn("tester/Documents/note.txt", mine)  # the backup has it: not walked

    def test_after_the_restore_what_was_to_be_taken_and_still_differs_is_not_explained(self):
        got = self.lines(when=compare.AFTER)
        self.assertEqual((got[("etc", "a.conf")].group, got[("var", "lib/fresh/x")].group),
                         (compare.NOT_EXPLAINED, compare.NOT_EXPLAINED))
        self.assertEqual(got[("etc", "fstab")].group, "install- or machine-bound")

    def test_an_account_of_the_image_is_no_difference(self):
        """compare._named, 7.8: an account in /usr/lib on this system that the backup's /etc does not name is in the
        image on both sides; found by the dry run on the host, 2026-12-08 (53 users of the image listed)."""
        row = lambda name, number: [name, "x", number, number, "", "/", "/sbin/nologin"]  # noqa: E731
        was = {"root": row("root", "0")}
        here = {"root": row("root", "0"), "mine": row("mine", "1001")}
        now = dict({"sshd": row("sshd", "74")}, **here)
        for kind in ("passwd", "group"):
            with self.subTest(kind=kind):
                got = {x.path: x for x in compare._named(kind, was, now, here, compare.BEFORE)}
                name = "user" if kind == "passwd" else "group"
                self.assertEqual(sorted(got), ["%s mine" % name])
                self.assertEqual(got["%s mine" % name].change, compare.ONLY_HERE)

    def test_the_kernel_arguments_by_token(self):
        got = self.lines()
        bound = [x for k, x in got.items() if k[0] == "kargs"]
        self.assertTrue(bound and all(x.group == differences.KARG_RULES[0].name for x in bound), bound)


class SummaryAndFile(LinesWorld):
    def test_a_row_per_group_the_values_under_it_and_every_line_in_the_file(self):
        ctx = self.ctx()
        found = compare.compute(ctx, compare.Inputs(bundlemod.open_bundle(ctx, RESTORE_HOME), RESTORE_HOME, VAR, False))
        text = compare.summary(found)
        self.assertTrue(any(t.startswith("  etc ") and compare.TAKEN in t and "2 paths" in t for t in text), text)
        self.assertTrue(any("not transferred: written by both systems" in t for t in text), text)
        self.assertTrue(any(t.strip().startswith("rd.luks.uuid=") for t in text), text)
        txt, data = compare.write(ctx, POOL + "/.atom-restore-restore", found, compare.BEFORE, {"home": "h"})
        saved = json.loads(self.read(data))
        self.assertEqual((saved["when"], saved["backup"], len(saved["lines"])), ("before", {"home": "h"}, len(found)))
        self.assertEqual(len(self.read(txt).splitlines()), len(found))

    def test_the_size_of_the_difference_is_what_is_taken_and_what_is_set_aside(self):
        lines = [compare.Line("etc", "a", "differs", [], compare.TAKEN, 10), compare.Line("var", "b", "new", [], compare.TAKEN, 5),
                 compare.Line("var", "c", "only here", [], compare.ASIDE, 7), compare.Line("etc", "d", "same", [], "other", 99)]
        self.assertEqual(compare.sizes(lines), {"taken": 15, "aside": 7})
        self.assertEqual(compare.sizes([]), {"taken": 0, "aside": 0})

    def test_nothing_is_written_by_a_dry_run(self):
        ctx = self.ctx(Fresh(self, pool_mounted=True, dry_run=True))
        compare.write(ctx, POOL + "/.atom-restore-restore", [], compare.BEFORE, {})
        self.assertFalse(os.path.exists(self.path(POOL + "/.atom-restore-restore/difference-before.json")))
