"""continuation.py: the reboots of `restore system`, the autostart that continues it and the line it says then (7.2, E.21)."""
import os
import stat
import zipfile

import helpers
from smartsnap import continuation, progress

POOL = helpers.POOL


class ContinuationTests(helpers.World):
    """E.21: the reboot is asked ([y/n], `--reboot` answers in advance); before it the tool is copied to the pool and an
    autostart entry runs it after the next login; the end of the restore removes both."""
    DEVICE = "/dev/disk/by-uuid/dc7b0513-914e-43a1-8fdc-afabbdac2189"

    def setUp(self):
        super().setUp()
        self.tool = self.put("/run/media/backup/atom-restore/atom-restore", "")
        with zipfile.ZipFile(self.tool, "w") as z:  # the built file is a zipapp
            z.writestr("__main__.py", "")
        self.put("/proc/sys/kernel/random/boot_id", "boot-1\n")
        self.put("/usr/bin/konsole", "")
        self.mkdir(POOL)

    def reboot(self, answer=False, auto=False, device=DEVICE, tool=True, dry_run=False):
        runner = helpers.FakeRunner([(["systemctl", "reboot"], 0, "", ""), (["logger"], 0, "", "")], dry_run=dry_run)
        ctx = self.make_ctx(runner)
        p = progress.Progress(ctx, POOL)
        p.state = {"format": 1, "steps": {}, "command": "atom-restore restore system --device /dev/sdb2",
                   "continue_device": device, "auto_reboot": auto}
        asked = []

        def ask(question):
            asked.append(question)
            return answer
        with helpers.mock.patch.object(continuation, "built_file", return_value=self.tool if tool else None):
            out = helpers.call(continuation.want_reboot, ctx, p, "A", ask)
        return out, asked, runner, p

    def entry(self):
        return self.read(continuation.AUTOSTART)

    def copy(self):
        return POOL + "/.atom-restore-restore/atom-restore"

    def test_declined_the_continuation_is_ready_and_the_command_is_named(self):
        out, asked, runner, _ = self.reboot(answer=False)
        self.assertEqual(out.code, 0, out)
        self.assertEqual(asked, ["Reboot now?"])
        self.assertEqual(runner.mutating_calls(), [])
        self.assertIn("Reboot now, then run the same command again to continue:\n  atom-restore restore system", out.out)
        self.assertEqual(stat.S_IMODE(os.stat(self.path(self.copy())).st_mode), 0o700)
        with open(self.tool, "rb") as a, open(self.path(self.copy()), "rb") as b:
            self.assertEqual(a.read(), b.read())  # the version that started the restore finishes it
        self.assertIn("Exec=konsole -e sudo %s restore system --device %s --hold-terminal\n" % (self.copy(), self.DEVICE), self.entry())
        self.assertIn("After the reboot and the login a terminal opens with: sudo", out.out)

    def test_yes_reboots(self):
        out, asked, runner, p = self.reboot(answer=True)
        self.assertEqual(asked, ["Reboot now?"])
        self.assertEqual(runner.mutating_calls(), [["logger", "--journald"], ["systemctl", "reboot"]])
        self.assertIn("Rebooting.", out.out)
        said = next(text for (argv, _), text in zip(runner.calls, runner.inputs) if argv[0] == "logger")
        self.assertIn("ATOM_RESTORE_PHASE=reboot\n", said)  # before the restart: the end entry may be lost (ADR-0152)
        self.assertEqual(p.state["reboot"], {"after": "A", "boot_id": "boot-1"})

    def test_the_reboot_flag_answers_in_advance_and_is_passed_on(self):
        out, asked, runner, _ = self.reboot(auto=True)
        self.assertEqual(asked, [])
        self.assertEqual(runner.mutating_calls(), [["logger", "--journald"], ["systemctl", "reboot"]])
        self.assertIn("--device %s --reboot --hold-terminal\n" % self.DEVICE, self.entry())

    def test_the_desktop_s_default_terminal_when_the_system_has_its_launcher(self):
        self.put("/usr/bin/xdg-terminal-exec", "")
        self.reboot()
        self.assertIn("Exec=xdg-terminal-exec -- sudo %s restore system --device %s" % (self.copy(), self.DEVICE),
                      self.entry())

    def test_another_terminal_when_there_is_no_konsole(self):
        os.remove(self.path("/usr/bin/konsole"))
        self.put("/usr/bin/ptyxis", "")
        self.reboot()
        self.assertIn("Exec=ptyxis -- sudo ", self.entry())

    def test_no_terminal_the_tool_is_copied_and_the_command_named(self):
        os.remove(self.path("/usr/bin/konsole"))
        out, _, _, _ = self.reboot()
        self.assertFalse(self.exists(continuation.AUTOSTART))
        self.assertTrue(self.exists(self.copy()))
        self.assertIn("No terminal program was found to open after the reboot; then run: sudo", out.out)

    def test_nothing_continues_without_a_luks_disk_or_the_built_file(self):
        for kw, why in (({"device": None}, "not a LUKS disk"), ({"tool": False}, "not from the built atom-restore file")):
            out, asked, _, _ = self.reboot(**kw)
            self.assertIn(why, out.out)
            self.assertEqual(asked, ["Reboot now?"])  # the reboot is still offered
            self.assertFalse(self.exists(continuation.AUTOSTART), kw)
            self.assertFalse(self.exists(self.copy()), kw)

    def test_a_dry_run_writes_nothing_and_asks_nothing(self):
        out, asked, runner, _ = self.reboot(dry_run=True, auto=True)
        self.assertEqual((asked, runner.mutating_calls()), ([], []))
        self.assertFalse(self.exists(continuation.AUTOSTART))
        self.assertFalse(self.exists(self.copy()))

    def test_the_end_of_the_restore_removes_both(self):
        _, _, runner, p = self.reboot()
        continuation.remove_continuation(self.make_ctx(runner), p)
        self.assertFalse(self.exists(continuation.AUTOSTART))
        self.assertFalse(self.exists(self.copy()))


class ContinuedLineTests(helpers.World):
    """ADR-0116: the first line of the run that continues over a reboot."""

    def line(self, after, steps=(), boot="boot-2"):
        self.put("/proc/sys/kernel/random/boot_id", boot + "\n")
        ctx = self.make_ctx(helpers.FakeRunner([]))
        p = progress.Progress(ctx, POOL)
        p.state = {"steps": {s: {} for s in steps}, "reboot": {"after": after, "boot_id": "boot-1"}}
        return continuation.continued_line(ctx, p)

    def test_after_phase_a_it_says_what_is_left_and_where_the_text_is(self):
        line = self.line("A")
        self.assertIn("after the reboot of phase A: phases B and C are left", line)
        self.assertIn(POOL + "/.atom-restore-restore/run.log", line)

    def test_after_phase_b_it_says_that_the_terminal_does_not_open_again(self):
        self.assertIn("phase C is left; when it ends this terminal does not open again", self.line("B"))

    def test_a_rerun_inside_the_next_phase_continues_nothing_new(self):
        self.assertIsNone(self.line("A", steps=("A0", "B1")))
        self.assertIsNone(self.line("B", steps=("B1", "C1")))

    def test_the_same_boot_is_not_a_continuation(self):
        self.assertIsNone(self.line("A", boot="boot-1"))

    def test_no_reboot_recorded_says_nothing(self):
        ctx = self.make_ctx(helpers.FakeRunner([]))
        p = progress.Progress(ctx, POOL)
        p.state = {"steps": {}}
        self.assertIsNone(continuation.continued_line(ctx, p))
