"""restore_selinux.py: the local changes of SELinux of the backup added with `semanage import` (spec 7.6), on the
recordings of the base VM image: the fresh system has local booleans of its own, and the backup one file context
more."""
import helpers
from fresh_system import POOL_LINE, Fresh, RestoreWorld

from smartsnap import errors, parsers
from smartsnap import restore_selinux as sel

POOL = helpers.POOL

ADDED = "fcontext -a -f a -t httpd_sys_content_t -r 's0' '/srv/www(/.*)?'"


class ParseTests(helpers.TestCase):
    def test_the_delete_lines_are_left_out(self):
        got = parsers.parse_semanage_export(helpers.fixture("semanage-export.txt"))
        self.assertEqual(got, ["boolean -m -1 selinuxuser_execmod", "boolean -m -1 virt_sandbox_use_all_caps",
                               "boolean -m -1 virt_use_nfs", ADDED, "permissive -a bootupd_t"])

    def test_a_line_of_another_kind_is_refused(self):
        with self.assertRaises(errors.Failure):
            parsers.parse_semanage_export("rm -rf /\n")


class ThroughTheCommandTests(RestoreWorld):
    def setUp(self):
        super().setUp()
        self.put("/etc/fstab", helpers.fixture("fresh-fstab") + POOL_LINE + "\n")

    def test_only_what_this_system_lacks_is_imported(self):
        self.backup(extra={sel.FILE: helpers.fixture("semanage-export.txt")})
        runner = Fresh(self, pool_mounted=True)
        out, _ = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertIn("the local changes of SELinux of the backup (semanage import, 7.6):\n          " + ADDED, out.out)
        imported = self.read(POOL + "/.atom-restore-restore/" + sel.IMPORT)
        self.assertEqual(imported, ADDED + "\n")  # neither the -D lines nor what is here already
        self.assertEqual(self.state()["steps"][sel.STEP]["imported"], [ADDED])
        self.assertIn(ADDED, runner.semanage)

    def test_without_selinux_or_without_the_file_nothing_is_done(self):
        self.backup(extra={sel.FILE: helpers.fixture("semanage-export.txt")})
        runner = Fresh(self, pool_mounted=True)
        runner.selinux = False
        out, _ = self.restore(runner)
        self.assertEqual(out.code, 0, out)
        self.assertEqual(self.state()["steps"][sel.STEP]["skipped"], "nothing to do")
        self.assertNotIn(["semanage", "import"], [c[:2] for c, _ in runner.calls])
