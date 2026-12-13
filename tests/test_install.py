import json
import os
import sys
import unittest
import zipfile
from unittest import mock

import helpers
from helpers import FakeRunner
from smartsnap import cli, config, differences, errors, install, preflight, render

FS_UUID = "fb6940c7-716a-4e33-8975-a1384c9c7ae1"
LUKS_UUID = "b9b80d18-072c-45b0-b7c7-df942d5f3c1b"
POOL = "/var/mnt/btr_pool"
GOOD_MOUNT = '{"filesystems":[{"target":"%s","source":"/dev/x","fstype":"btrfs","options":"rw,subvolid=5,compress=zstd:1"}]}' % POOL
NO_COMPRESS = GOOD_MOUNT.replace(",compress=zstd:1", "")


def fstab_text(pool_uuid=FS_UUID, with_pool=True):
    lines = ["UUID=%s / btrfs subvol=root,compress=zstd:1,ro 0 0" % FS_UUID,
             "UUID=%s /home btrfs subvol=home,compress=zstd:1 0 0" % FS_UUID,
             "UUID=%s /var btrfs subvol=var,compress=zstd:1 0 0" % FS_UUID]
    if with_pool:
        lines.append("UUID=%s %s btrfs subvolid=5,compress=zstd:1,nofail 0 0" % (pool_uuid, POOL))
    return "\n".join(lines) + "\n"


def rules(**over):
    r = {
        "btrbk": (0, "btrbk command line client, version 0.32.7\n", ""),
        # the shape of fresh-findmnt-sysroot.txt, with the UUIDs of this machine (appendix A)
        "sysroot": (0, "/dev/mapper/luks-%s %s\n" % (LUKS_UUID, FS_UUID), ""),
        "mount": (0, GOOD_MOUNT, ""),
        "snapper": (127, "", "not configured"),
        "enabled": (1, "disabled\n", ""),
        "hourly": (1, "disabled\n", ""),
        "send_timer": (1, "disabled\n", ""),
        "check_timer": (1, "disabled\n", ""),
        "active": (3, "inactive\n", ""),
        "version": (0, "atom-restore 0.1.0-m2\n", ""),
        "status": (0, helpers.fixture("rpm-ostree-status.json"), ""),
        "subvols": (0, "ID 257 gen 1 top level 5 path home\nID 258 gen 1 top level 5 path var\n", ""),
    }
    r.update(over)
    return [
        (["btrbk", "--version"], *r["btrbk"]),
        (["findmnt", "-n", "-o", "SOURCE,UUID", "--nofsroot", "/sysroot"], *r["sysroot"]),
        (["findmnt", "-J", "-M"], *r["mount"]),
        (["snapper", "list-configs"], *r["snapper"]),
        (["systemctl", "is-enabled", "btrbk.timer"], *r["enabled"]),
        (["systemctl", "is-enabled", "atom-restore-snapshot.timer"], *r["hourly"]),
        (["systemctl", "is-enabled", "atom-restore-send.timer"], *r["send_timer"]),
        (["systemctl", "is-enabled", "atom-restore-check.timer"], *r["check_timer"]),
        (["systemctl", "is-active", "atom-restore-send.timer"], 0, "active\n", ""),
        (["systemctl", "is-active", "atom-restore-check.timer"], 0, "active\n", ""),
        (["systemctl", "disable", "--now", "atom-restore-snapshot.timer"], 0, "", ""),
        (["systemctl", "is-active", "btrbk.timer"], *r["active"]),
        (["systemctl", "daemon-reload"], 0, "", ""),
        (["udevadm", "control", "--reload"], 0, "", ""),
        (["systemctl", "disable", "--now", "btrbk.timer"], 0, "", ""),
        (["systemctl", "enable", "--now"], 0, "", ""),
        (["systemctl", "reenable"], 0, "", ""),
        ([render.INSTALL_BIN, "--version"], *r["version"]),
        (["rpm-ostree", "status", "--json"], *r["status"]),
        (["btrfs", "subvolume", "list", POOL], *r["subvols"]),
        (["lsattr", "-d"], 0, helpers.fixture("lsattr-cow.txt"), ""),
    ]


LAYOUT_RULES = [(["btrfs", "subvolume", "list"], 0,
                 "ID 257 gen 1 top level 5 path home\nID 258 gen 1 top level 5 path var\n", ""),
                (["rpm-ostree", "status", "--json"], 0, helpers.fixture("rpm-ostree-status.json"), "")]


class World(helpers.World):
    """A temporary system root with a built-looking tool next to a btrbk script."""

    def setUp(self):
        super().setUp()
        self.put("/etc/passwd", helpers.PASSWD)
        self.put("/etc/fstab", fstab_text())
        self.zip = self.path("/dist/atom-restore")
        self.mkdir("/dist")
        with zipfile.ZipFile(self.zip, "w") as z:
            z.writestr("__main__.py", "print('hi')\n")
        self.put("/dist/btrbk", "#!/usr/bin/perl\n# btrbk 0.32.7\n")
        self.mkdir(POOL + "/home/pedro")
        self.mkdir(POOL + "/var")
        self.runner = FakeRunner(rules())
        patcher = mock.patch.object(install, "LARGE_FILE_BYTES", install.LARGE_FILE_BYTES)
        patcher.start()  # a test may lower the limit; it comes back afterwards
        self.addCleanup(patcher.stop)

    def ctx(self, cfg=None, environ=None, runner=None):
        return self.make_ctx(runner or self.runner, cfg or config.Config(),
                             environ={"SUDO_USER": "pedro"} if environ is None else environ)

    def plan(self, **kw):
        return install.plan_install(self.ctx(**kw), self.zip)

    def apply(self, plan=None, choices=None, ctx=None):
        """Apply with the answers of the template given (the defaults when None); asking is CommandTests'."""
        ctx = ctx or self.ctx()
        result = helpers.call(install.apply_install, ctx, plan or install.plan_install(ctx, self.zip),
                              choices or install.Choices())
        if isinstance(result.code, errors.ProgramError):
            raise result.code
        return result.out + result.err  # the warnings are on stderr (text.warn)

    def mutating(self):
        return self.runner.mutating_calls()


class PlanTests(World):
    def test_fresh_system(self):
        p = self.plan()
        self.assertEqual([(a.path, a.kind) for a in p.binaries],
                         [(render.INSTALL_BIN, "new"), (render.BTRBK_BIN, "new")])
        self.assertEqual(p.config_kind, "new")
        self.assertEqual(p.config_added, ["blackbox", "check", "exclude", "mirror", "pool", "snapshot_dir", "subvolumes", "target", "user"])
        self.assertEqual(len(p.files), 7)  # E.8: btrbk.conf, the udev rule, five units
        self.assertTrue(all(a.kind == "new" and a.mode == 0o644 for a in p.files))
        self.assertEqual(p.warnings, [])
        self.assertIsNone(p.old_timer)
        self.assertEqual(p.large_files, [])
        self.assertEqual(p.snapshot_dir, POOL + "/_btrbk_snap")

    def test_an_image_that_is_not_a_flagship_is_installed_with_a_warning(self):
        """ADR-0037, ADR-0038: Aurora (synthetic from the recorded status) passes, and the plan says it is untested."""
        aurora = helpers.fixture("rpm-ostree-status.json").replace("bazzite-nvidia-open:stable", "aurora:stable")
        self.runner = FakeRunner(rules(status=(0, aurora, "")))
        p = self.plan()
        self.assertEqual(len(p.warnings), 1)
        self.assertIn("warning: this system runs the image ghcr.io/ublue-os/aurora, which atom-restore is not tested on "
                      "(it is tested on Bazzite)", install.format_plan(p))
        self.assertEqual(p.config_kind, "new")  # the rest of the plan as on a flagship

    def test_the_snapshot_directory_is_created_once(self):
        # btrbk does not run without it, and a fresh system has none (spec E.11)
        self.apply()
        self.assertTrue(os.path.isdir(self.path(POOL + "/_btrbk_snap")))
        self.assertIsNone(self.plan().snapshot_dir)

    def test_the_plan_changes_nothing(self):
        self.plan()
        self.assertFalse(self.mutating())
        self.assertFalse(self.exists("/etc/atom-restore"))
        self.assertFalse(self.exists("/usr/local/bin/atom-restore"))

    def test_the_binary_is_the_zipapp_itself(self):
        with open(self.zip, "rb") as fh:
            self.assertEqual(self.plan().binaries[0].data, fh.read())
        self.assertEqual(self.plan().binaries[0].mode, 0o755)

    def test_not_running_from_the_built_file(self):
        script = os.path.join(self.root, "atom-restore-script")
        self.put("atom-restore-script", "#!/usr/bin/env python3\n")
        with self.assertRaises(errors.PreconditionError) as cm:
            install.plan_install(self.ctx(), script)
        self.assertIn("python3 tools/build.py", str(cm.exception))

    def test_not_running_from_the_built_file_is_a_warning_in_a_dry_run(self):
        script = os.path.join(self.root, "atom-restore-script")
        self.put("atom-restore-script", "#!/usr/bin/env python3\n")
        runner = FakeRunner(rules(), dry_run=True)
        p = install.plan_install(self.ctx(runner=runner), script)
        self.assertEqual(p.binaries, [])
        self.assertTrue([w for w in p.warnings if "tools/build.py" in w])

    def test_btrbk_next_to_the_tool_is_copied(self):
        p = self.plan()
        self.assertEqual(p.binaries[1].data, b"#!/usr/bin/perl\n# btrbk 0.32.7\n")

    def test_btrbk_already_installed_is_kept(self):
        os.remove(self.path("/dist/btrbk"))
        p = self.plan()
        self.assertEqual([a.path for a in p.binaries], [render.INSTALL_BIN])
        self.assertTrue([n for n in p.notes if "btrbk" in n and "0.32.7" in n])

    def test_no_btrbk_anywhere(self):
        os.remove(self.path("/dist/btrbk"))
        self.runner = FakeRunner(rules(btrbk=(127, "", "")))
        with self.assertRaises(errors.PreconditionError) as cm:
            self.plan()
        self.assertIn("next to the atom-restore file", str(cm.exception))

    def test_btrbk_too_old_is_not_accepted_as_installed(self):
        os.remove(self.path("/dist/btrbk"))
        self.runner = FakeRunner(rules(btrbk=(0, "btrbk command line client, version 0.31.0\n", "")))
        with self.assertRaises(errors.PreconditionError):
            self.plan()

    def test_second_run_finds_everything_unchanged(self):
        self.apply()
        p = self.plan()
        self.assertTrue(all(a.kind == "unchanged" for a in p.binaries + p.files))
        self.assertIsNone(p.config_text)
        self.assertEqual(p.config_kind, "unchanged")

    def test_a_changed_generated_file_is_found_and_restored(self):
        self.apply()
        path = "/etc/atom-restore/btrbk.conf"
        self.put(path, "edited by hand\n")
        p = self.plan()
        self.assertEqual({a.path: a.kind for a in p.files}[path], "changed")
        self.apply(p)
        self.assertIn("volume /var/mnt/btr_pool", self.read(path))

    def test_a_changed_mode_counts_as_a_change(self):
        self.apply()
        os.chmod(os.path.join(self.root, "etc/atom-restore/btrbk.conf"), 0o600)
        self.assertEqual({a.path: a.kind for a in self.plan().files}["/etc/atom-restore/btrbk.conf"], "changed")


class ConfigPlanTests(World):
    def test_an_existing_config_keeps_its_values_and_gets_the_keys_it_lacks(self):
        """ADR-0083: the file is written again from the model; a value it has is never changed."""
        self.put("etc/atom-restore/config.json", helpers.config_json(user="pedro", pool="/var/mnt/btr_pool", exclude=[
            {"path": "/var/home/pedro/NoBackup", "nocow": False}]))
        cfg = config.load_config(os.path.join(self.root, "etc/atom-restore/config.json"))  # as `main` loads it
        p = self.plan(cfg=cfg)
        self.assertEqual(p.config_added, ["blackbox", "check", "mirror", "snapshot_dir", "subvolumes", "target"])
        self.assertEqual(p.config_kind, "changed")
        new = json.loads(p.config_text)
        self.assertEqual((new["user"], new["exclude"], new["format"]),
                         ("pedro", [{"path": "/var/home/pedro/NoBackup", "nocow": False}], 1))

    def test_complete_config_is_left_alone(self):
        self.apply()
        self.assertIsNone(self.plan().config_text)

    def test_user_from_the_config_wins_over_sudo_user(self):
        self.put("etc/atom-restore/config.json", helpers.config_json(user="pedro"))
        cfg = config.load_config(os.path.join(self.root, "etc/atom-restore/config.json"))  # as `main` loads it
        self.assertNotIn("user", self.plan(cfg=cfg, environ={}).config_added)

    def test_no_user_at_all(self):
        with self.assertRaises(errors.PreconditionError):
            self.plan(environ={})
        with self.assertRaises(errors.PreconditionError):
            self.plan(environ={"SUDO_USER": "root"})

    def test_unknown_user(self):
        with self.assertRaises(errors.Failure):
            self.plan(environ={"SUDO_USER": "nobody-here"})

    def test_a_config_toml_of_an_earlier_version_is_named_not_read(self):
        """ADR-0083: no reader of the old TOML; the plan says how its disks and exclusions are recorded again."""
        self.put("etc/atom-restore/config.toml", 'user = "pedro"\n[[target]]\n')
        warnings = self.plan().warnings
        self.assertTrue(any("config.toml is of an earlier version and is not read" in w and "disk adopt" in w
                            and "exclude add" in w for w in warnings), warnings)


class FileWriteTests(World):
    def test_apply_writes_and_reads_back(self):
        self.apply()
        for a in self.plan().binaries + self.plan().files:
            self.assertEqual(a.kind, "unchanged", a.path)
        self.assertEqual(os.stat(os.path.join(self.root, "usr/local/bin/atom-restore")).st_mode & 0o7777, 0o755)
        self.assertEqual(os.stat(os.path.join(self.root, "etc/atom-restore/btrbk.conf")).st_mode & 0o7777, 0o644)
        self.assertEqual(json.loads(self.read("/etc/atom-restore/config.json"))["user"], "pedro")
        self.assertEqual(os.stat(os.path.join(self.root, "etc/atom-restore/config.json")).st_mode & 0o7777, 0o644)

    def test_the_new_config_loads(self):
        self.apply()
        cfg = config.load_config(os.path.join(self.root, "etc/atom-restore/config.json"))
        self.assertEqual((cfg.pool, cfg.user, cfg.subvolumes), (POOL, "pedro", ["home", "var"]))

    def test_systemd_and_udev_are_reloaded_when_a_unit_changed(self):
        self.apply()
        self.assertIn(["systemctl", "daemon-reload"], self.mutating())
        self.assertIn(["udevadm", "control", "--reload"], self.mutating())

    def test_nothing_to_do_means_no_reload(self):
        self.apply()
        self.runner.calls.clear()
        self.apply()
        self.assertFalse([c for c in self.mutating() if c[0] in ("systemctl", "udevadm")])

    def test_unchanged_files_are_not_rewritten(self):
        self.apply()
        p = os.path.join(self.root, "etc/atom-restore/btrbk.conf")
        before = os.stat(p).st_ino
        self.apply()
        self.assertEqual(os.stat(p).st_ino, before)

    def test_the_installed_program_must_run(self):
        self.runner = FakeRunner(rules(version=(1, "", "bad interpreter")))
        with self.assertRaises(errors.VerificationError):
            self.apply()

    def test_an_interrupted_install_is_repeated_by_running_it_again(self):
        plan = self.plan()
        helpers.call(install._write, self.ctx(), plan.files[0])  # one file written, then "the power went"
        again = self.plan()
        self.assertEqual([a.kind for a in again.files].count("unchanged"), 1)
        self.apply(again)
        self.assertTrue(all(a.kind == "unchanged" for a in self.plan().files))


class OldTimerTests(World):
    def enabled(self):
        return FakeRunner(rules(enabled=(0, "enabled\n", ""), active=(0, "active\n", "")))

    def test_detected(self):
        self.runner = self.enabled()
        self.assertEqual(self.plan().old_timer, "enabled, active")

    def test_not_enabled(self):
        self.assertIsNone(self.plan().old_timer)

    def test_no_systemctl(self):
        self.runner = FakeRunner(rules(), missing=["systemctl"])
        self.assertIsNone(self.plan().old_timer)

    def test_disabled_by_default(self):
        self.runner = self.enabled()
        self.apply()
        self.assertIn(["systemctl", "disable", "--now", "btrbk.timer"], self.mutating())

    def test_kept_when_switched_off(self):
        self.runner = self.enabled()
        out = self.apply(choices=install.Choices(disable_old=False))
        self.assertNotIn(["systemctl", "disable", "--now", "btrbk.timer"], self.mutating())
        self.assertIn("btrbk.timer stays enabled", out)

    def test_disabling_the_old_timer_without_enabling_a_new_one_is_said_loudly(self):
        self.runner = self.enabled()
        out = self.apply()
        self.assertIn("only plugging in the backup disk backs up now", out)
        self.assertIn("--enable-timers", out)

    def test_no_such_warning_when_the_new_timer_is_enabled_or_the_old_one_stays(self):
        self.runner = self.enabled()
        self.assertNotIn("only plugging in", self.apply(choices=install.Choices(enable=True)))
        self.runner = self.enabled()
        self.assertNotIn("only plugging in", self.apply(choices=install.Choices(disable_old=False)))  # it still runs

    def test_its_files_are_not_touched(self):
        self.runner = self.enabled()
        self.put("etc/btrbk/btrbk.conf", "old config\n")
        self.put("etc/systemd/system/btrbk.timer", "old timer\n")
        self.apply()
        self.assertEqual(self.read("/etc/btrbk/btrbk.conf"), "old config\n")
        self.assertEqual(self.read("/etc/systemd/system/btrbk.timer"), "old timer\n")


class ArchiveModelTests(World):
    """M3.5: a machine installed before D9 has the hourly timer and two btrbk configs; they go.
    Migration code (E.11): these tests are removed together with it."""

    OLD = ("/etc/atom-restore/btrbk-local.conf", "/etc/atom-restore/btrbk-send.conf",
           "/etc/systemd/system/atom-restore-snapshot.service", "/etc/systemd/system/atom-restore-snapshot.timer")

    def old_machine(self, hourly_enabled=True):
        for p in self.OLD:
            self.put(p, "# Generated by atom-restore.\n")
        self.runner = FakeRunner(rules(hourly=(0, "enabled\n", "") if hourly_enabled else (1, "disabled\n", "")))

    def test_the_plan_names_them(self):
        self.old_machine()
        out = install.format_plan(self.plan())
        self.assertIn("from before the mirror model (spec D9), removed:", out)
        self.assertIn("atom-restore-snapshot.timer is enabled; it is disabled", out)
        for p in self.OLD:
            self.assertIn(p, out)

    def test_the_hourly_timer_is_disabled_and_the_files_removed(self):
        self.old_machine()
        self.apply()
        self.assertIn(["systemctl", "disable", "--now", "atom-restore-snapshot.timer"], self.mutating())
        for p in self.OLD:
            self.assertFalse(self.exists(p), p)
        self.assertTrue(self.exists("/etc/atom-restore/btrbk.conf"))
        calls = self.mutating()
        self.assertLess(calls.index(["systemctl", "disable", "--now", "atom-restore-snapshot.timer"]),
                        calls.index(["systemctl", "daemon-reload"]))

    def test_a_disabled_hourly_timer_is_left_alone_but_its_files_go(self):
        self.old_machine(hourly_enabled=False)
        self.apply()
        self.assertNotIn(["systemctl", "disable", "--now", "atom-restore-snapshot.timer"], self.mutating())
        self.assertFalse(self.exists("/etc/systemd/system/atom-restore-snapshot.timer"))

    def test_nothing_of_it_on_a_new_machine(self):
        self.assertNotIn("from before the mirror model", install.format_plan(self.plan()))


class MovedUnitsTests(World):
    """E.8, E.11: the units moved from /usr/local/lib/systemd/system, below /var, to /etc/systemd/system; an earlier
    install's copies go, and its enabled timers are re-enabled. Migration code (E.11): removed together with it."""
    UNITS = ("atom-restore-check.service", "atom-restore-check.timer", "atom-restore-notify@.service",
             "atom-restore-send.service", "atom-restore-send.timer")

    def earlier_install(self, send_enabled=True):
        for name in self.UNITS:
            self.put("/usr/local/lib/systemd/system/" + name, "# Generated by atom-restore.\n")
        self.runner = FakeRunner(rules(send_timer=(0, "enabled\n", "") if send_enabled else (1, "disabled\n", "")))

    def test_the_copies_in_usr_local_go_and_the_enabled_timer_is_re_enabled(self):
        self.earlier_install()
        out = install.format_plan(self.plan())
        self.assertIn("units of an earlier install, moved to /etc/systemd/system (spec E.8), removed here:", out)
        self.apply()
        for name in self.UNITS:
            self.assertFalse(self.exists("/usr/local/lib/systemd/system/" + name), name)
            self.assertTrue(self.exists("/etc/systemd/system/" + name), name)
        calls = self.mutating()
        self.assertIn(["systemctl", "reenable", "atom-restore-send.timer"], calls)
        self.assertLess(calls.index(["systemctl", "daemon-reload"]), calls.index(["systemctl", "reenable", "atom-restore-send.timer"]))

    def test_a_timer_that_was_not_enabled_stays_so(self):
        self.earlier_install(send_enabled=False)
        self.apply()
        self.assertFalse([c for c in self.mutating() if c[:2] == ["systemctl", "reenable"]])
        self.assertFalse(self.exists("/usr/local/lib/systemd/system/atom-restore-send.timer"))

    def test_nothing_of_it_on_a_new_machine(self):
        self.assertNotIn("units of an earlier install", install.format_plan(self.plan()))


class TimersTests(World):
    def big(self):
        install.LARGE_FILE_BYTES = 100
        with open(os.path.join(self.root, "var/mnt/btr_pool/home/pedro/big.iso"), "wb") as fh:
            fh.write(b"x" * 20000)

    def enable_calls(self):
        return [c for c in self.mutating() if c[:3] == ["systemctl", "enable", "--now"]]

    def test_timers_are_not_enabled_by_default(self):
        self.apply()
        self.assertFalse(self.enable_calls())

    def test_enabled_on_request(self):
        self.apply(choices=install.Choices(enable=True))
        self.assertEqual(self.enable_calls(), [["systemctl", "enable", "--now", "atom-restore-send.timer",
                                                "atom-restore-check.timer"]])

    def test_the_ready_timers_are_timers_that_exist(self):
        self.assertTrue(set(install.READY_TIMERS) <= set(install.TIMERS))
        out = install.format_plan(self.plan())
        self.assertIn("written, not enabled: atom-restore-send.timer, atom-restore-check.timer", out)
        self.assertNotIn("not yet enabled", out)  # every timer has its command now

    def test_a_timer_whose_command_is_missing_is_left_out_and_said_so(self):
        with mock.patch.object(install, "READY_TIMERS", ("atom-restore-send.timer",)):
            out = install.format_plan(self.plan())
            self.apply(choices=install.Choices(enable=True))
        self.assertIn("not yet enabled by --enable-timers", out)
        self.assertIn("atom-restore-check.timer", out.split("not yet enabled by --enable-timers")[1])
        self.assertEqual(self.enable_calls(), [["systemctl", "enable", "--now", "atom-restore-send.timer"]])

    def test_timers_that_are_enabled_are_not_called_off(self):
        # Host, 2026-11-21: a second `install` without --enable-timers said "not enabled" of two enabled timers.
        self.runner = FakeRunner(rules(send_timer=(0, "enabled\n", ""), check_timer=(0, "enabled\n", "")))
        out = install.format_plan(self.plan())
        self.assertIn("timers: enabled: atom-restore-send.timer, atom-restore-check.timer\n", out + "\n")
        self.assertNotIn("not enabled", out)

    def test_one_enabled_one_not(self):
        self.runner = FakeRunner(rules(send_timer=(0, "enabled\n", "")))
        self.assertIn("timers: enabled: atom-restore-send.timer; written, not enabled: atom-restore-check.timer",
                      install.format_plan(self.plan()))
        self.apply(choices=install.Choices(enable=True))
        self.assertEqual(self.enable_calls(), [["systemctl", "enable", "--now", "atom-restore-check.timer"]])

    def test_none_enabled(self):
        self.assertIn("timers: written, not enabled: atom-restore-send.timer, atom-restore-check.timer",
                      install.format_plan(self.plan()))

    def test_large_files_are_named_next_to_the_item_that_enables_the_timers(self):
        self.big()
        plan = self.plan()
        self.assertEqual(install.choice_items(plan), ["timers"])
        lines = install.choice_lines(plan, install.Choices(enable=True))
        self.assertIn("  1 yes  enable atom-restore-send.timer, atom-restore-check.timer", lines)
        self.assertIn("1 file(s) of 1 GiB or more enter every snapshot", lines[2])


class NotRestoredTests(World):
    """10.5 step 4: next to the large files, what the backups will not hold (the list of differences, E.23), measured
    now; /etc and the kernel arguments as one line."""

    def test_the_subvolumes_and_the_rules_of_var_with_their_sizes(self):
        nested = "ID 257 gen 1 top level 5 path home\nID 258 gen 1 top level 5 path var\nID 300 gen 1 top level 258 path var/lib/machines\n"
        self.runner = FakeRunner(rules(subvols=(0, nested, "")))
        self.mkdir(POOL + "/var/lib/machines")
        text = install.format_plan(self.plan())
        self.assertIn("\n\nnot in the backups, so a restore does not bring them back", text)  # apart from the list above
        self.assertIn("subvolumes of other programs: a snapshot does not hold them:\n", text)
        self.assertIn("/var/lib/machines", text)
        self.assertIn("caches and temporary files (cache, tmp)", text)
        etc_and_kargs = len([r for r in differences.PROGRAM_RULES if r.what in ("etc", "kargs")])
        self.assertIn("  and %d rule(s) of /etc and of the kernel arguments" % etc_and_kargs, text)


class LargeFilesTests(World):
    def setUp(self):
        super().setUp()
        install.LARGE_FILE_BYTES = 10000

    def make(self, rel, size):
        p = os.path.join(self.root, "var/mnt/btr_pool", rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as fh:
            fh.write(b"x" * size)

    def test_found_largest_first_with_the_path_the_user_knows(self):
        self.make("home/pedro/a.iso", 30000)
        self.make("home/pedro/Projects/b.img", 50000)
        self.make("var/lib/c.bin", 20000)
        self.make("home/pedro/small.txt", 10)
        found = self.plan().large_files
        self.assertEqual([p for p, _ in found], ["/home/pedro/Projects/b.img", "/home/pedro/a.iso", "/var/lib/c.bin"])
        self.assertTrue(all(size >= 10000 for _, size in found))

    def test_symlinks_are_not_followed(self):
        self.make("home/pedro/a.iso", 30000)
        os.symlink(os.path.join(self.root, "var/mnt/btr_pool/home/pedro/a.iso"),
                   os.path.join(self.root, "var/mnt/btr_pool/home/pedro/link.iso"))
        self.assertEqual([p for p, _ in self.plan().large_files], ["/home/pedro/a.iso"])

    def test_a_directory_on_another_device_is_a_nested_subvolume_and_is_skipped(self):
        self.make("home/pedro/vm/disk.img", 50000)
        self.make("home/pedro/a.iso", 30000)
        real = os.stat

        class FakeStat:
            def __init__(self, st, dev):
                self.__dict__.update({k: getattr(st, k) for k in dir(st) if k.startswith("st_")})
                self.st_dev = dev

        vm = os.path.join(self.root, "var/mnt/btr_pool/home/pedro/vm")
        orig_scandir = os.scandir

        def scandir(path):
            it = orig_scandir(path)

            class Wrapper:
                def __enter__(s):
                    s.entries = list(it.__enter__())
                    return iter([_Entry(e, vm) for e in s.entries])

                def __exit__(s, *a):
                    return it.__exit__(*a)
            return Wrapper()

        class _Entry:
            def __init__(s, e, vm):
                s._e, s.path, s.name = e, e.path, e.name
                s._vm = vm

            def stat(s, follow_symlinks=True):
                st = s._e.stat(follow_symlinks=follow_symlinks)
                return FakeStat(st, st.st_dev + 1) if s.path == s._vm else st

            def is_dir(s, follow_symlinks=True):
                return s._e.is_dir(follow_symlinks=follow_symlinks)

            def is_file(s, follow_symlinks=True):
                return s._e.is_file(follow_symlinks=follow_symlinks)

        with mock.patch.object(install.os, "scandir", scandir):
            found = [p for p, _ in self.plan().large_files]
        self.assertEqual(found, ["/home/pedro/a.iso"])
        self.assertTrue(real)  # (os.stat itself is untouched)

    def test_the_list_is_shown_and_capped(self):
        for i in range(12):
            self.make("home/pedro/f%02d.bin" % i, 10000 + i)
        text = install.format_plan(self.plan())
        self.assertIn("... and 2 more", text)
        self.assertIn("atom-restore exclude add", text)


class ProblemTests(World):
    def test_good_system_has_no_warnings(self):
        self.assertEqual(self.plan().warnings, [])

    def test_the_luks_uuid_in_the_pool_line(self):
        self.put("etc/fstab", fstab_text(pool_uuid=LUKS_UUID))
        w = self.plan().warnings
        self.assertEqual(len(w), 1)
        self.assertIn(LUKS_UUID, w[0])
        self.assertIn(FS_UUID, w[0])
        self.assertIn("nofail", w[0])

    def test_a_label_in_the_pool_line(self):
        self.put("etc/fstab", fstab_text().replace("UUID=%s %s" % (FS_UUID, POOL), "LABEL=pool %s" % POOL))
        w = self.plan().warnings
        self.assertEqual(len(w), 1)
        self.assertIn("mounts LABEL=pool", w[0])
        self.assertIn(FS_UUID, w[0])

    def test_no_pool_line(self):
        self.put("etc/fstab", fstab_text(with_pool=False))
        w = self.plan().warnings
        self.assertEqual(len(w), 1)
        self.assertIn("not in /etc/fstab", w[0])
        self.assertIn("UUID=%s" % FS_UUID, w[0])

    def test_the_fstab_is_never_changed(self):
        self.put("etc/fstab", fstab_text(pool_uuid=LUKS_UUID))
        before = self.read("/etc/fstab")
        self.apply()
        self.assertEqual(self.read("/etc/fstab"), before)

    def test_compression_not_in_effect(self):
        self.runner = FakeRunner(rules(mount=(0, NO_COMPRESS, "")))
        w = self.plan().warnings
        self.assertEqual(len(w), 1)
        self.assertIn("compression is not in effect", w[0])

    def test_snapper_on_home(self):
        out = "Config | Subvolume\n-------+----------\nhome   | /var/home\n"
        self.runner = FakeRunner(rules(snapper=(0, out, "")))
        w = self.plan().warnings
        self.assertEqual(len(w), 1)
        self.assertIn("snapper", w[0])
        self.assertIn("(disable it: sudo snapper -c home delete-config)", w[0])  # no ujust on this system

    def test_snapper_on_home_is_disabled_the_image_s_way_where_it_has_ujust(self):
        self.put("/usr/bin/ujust", "")
        out = "Config | Subvolume\n-------+----------\nhome   | /var/home\n"
        self.runner = FakeRunner(rules(snapper=(0, out, "")))
        self.assertIn("(disable it: ujust configure-snapshots)", self.plan().warnings[0])

    def test_snapper_on_something_else_is_fine(self):
        out = "Config | Subvolume\n-------+----------\nroot   | /\n"
        self.runner = FakeRunner(rules(snapper=(0, out, "")))
        self.assertEqual(self.plan().warnings, [])


class PreflightSkipTests(World):
    def test_install_can_run_without_btrbk(self):
        self.runner = FakeRunner(rules() + LAYOUT_RULES)
        results = preflight.run_preflight(self.ctx(), skip=("btrbk",))
        self.assertNotIn("btrbk", " ".join(r.name for r in results))

    def test_other_commands_still_need_it(self):
        self.runner = FakeRunner(rules(btrbk=(127, "", "")) + LAYOUT_RULES)
        names = [r.name for r in preflight.run_preflight(self.ctx())]
        self.assertTrue([n for n in names if n.startswith("btrbk")])

    def test_the_install_profile_skips_exactly_that(self):
        self.assertEqual(cli.INSTALL["skip_checks"], ("btrbk",))
        self.assertTrue(cli.INSTALL["lock"] and cli.INSTALL["config"] and cli.INSTALL["preflight"])
        for profile in (cli.READS, cli.CHANGES, cli.PORTABLE):
            self.assertEqual(profile.get("skip_checks", ()), ())
        self.assertEqual({k for k, _ in preflight.CHECKS},
                         {"ostree", "image", "root", "layout", "fstab", "pool", "btrbk"})


class CommandTests(World):
    def run_cmd(self, *argv, answers=()):
        """`answers`: the lines typed at the questions, in order, then the end of input (as with no terminal)."""
        answers = list(answers)
        self.asked = []

        def line(question):
            self.asked.append(question)
            return answers.pop(0) if answers else None
        args = cli.build_parser().parse_args(["install"] + list(argv))
        with mock.patch.object(sys, "argv", [self.zip]):
            result = helpers.call(install.cmd_install, self.ctx(), args, line=line)
        return result.code, result.out

    def test_dry_run_prints_the_plan_and_writes_nothing(self):
        self.runner = FakeRunner(rules(), dry_run=True)
        code, out = self.run_cmd("--dry-run")
        self.assertEqual(code, 0)
        for expected in ("programs:", "/usr/local/bin/atom-restore", "generated files:", "/etc/udev/rules.d/90-atom-restore.rules",
                         "keys to add: blackbox, check, exclude, mirror, pool, snapshot_dir, subvolumes, target, user", "file is created",
                         "written, not enabled: atom-restore-send.timer", "  1 no   enable atom-restore-send.timer",
                         "dry run: nothing was changed"):
            self.assertIn(expected, out)
        self.assertFalse(self.exists("/etc/atom-restore"))
        self.assertFalse(self.exists("/usr/local/bin/atom-restore"))
        self.assertFalse(self.mutating())

    def test_real_run(self):
        code, out = self.run_cmd(answers=[""])  # Enter takes the choices
        self.assertEqual(code, 0)
        self.assertEqual(self.asked, ["Take these? [Y/n]"])
        self.assertIn("installing:", out)
        self.assertIn("wrote /etc/atom-restore/btrbk.conf", out)
        self.assertTrue(self.exists("/etc/atom-restore/config.json"))
        self.assertFalse([c for c in self.mutating() if c[:2] == ["systemctl", "enable"]])

    def test_without_a_terminal_nothing_is_written(self):
        """Section 8: nothing is changed before the final confirmation; no terminal is no (exit 4)."""
        code, _ = self.run_cmd()
        self.assertIsInstance(code, errors.Declined)
        self.assertIn("--yes", str(code))
        self.assertFalse(self.exists("/etc/atom-restore"))
        self.assertFalse(self.exists("/usr/local/bin/atom-restore"))
        self.assertFalse(self.mutating())

    def test_yes_takes_the_choices_with_the_flags_and_asks_nothing(self):
        self.runner = FakeRunner(rules(enabled=(0, "enabled\n", ""), active=(0, "active\n", "")))
        code, out = self.run_cmd("--yes", "--enable-timers", "--keep-btrbk-timer")
        self.assertEqual(code, 0)
        self.assertEqual(self.asked, [])
        self.assertIn("  1 no   disable btrbk.timer", out)
        self.assertIn("  2 yes  enable atom-restore-send.timer, atom-restore-check.timer", out)
        self.assertNotIn(["systemctl", "disable", "--now", "btrbk.timer"], self.mutating())
        self.assertIn(["systemctl", "enable", "--now", "atom-restore-send.timer", "atom-restore-check.timer"], self.mutating())

    def test_an_item_switched_at_the_question(self):
        self.runner = FakeRunner(rules(enabled=(0, "enabled\n", ""), active=(0, "active\n", "")))
        code, out = self.run_cmd(answers=["n", "1 2", "", "y"])
        self.assertEqual(code, 0)
        self.assertEqual(self.asked, ["Take these? [Y/n]", "Numbers to switch (1-2), an empty line ends:",
                                      "Numbers to switch (1-2), an empty line ends:", "Apply? [y/n/q]"])
        self.assertIn("  1 no   disable btrbk.timer", out)  # the table shown again after the switch
        self.assertNotIn(["systemctl", "disable", "--now", "btrbk.timer"], self.mutating())
        self.assertIn(["systemctl", "enable", "--now", "atom-restore-send.timer", "atom-restore-check.timer"], self.mutating())

    def test_q_stops_without_a_change(self):
        code, _ = self.run_cmd(answers=["n", "", "q"])
        self.assertIsInstance(code, errors.Declined)
        self.assertFalse(self.exists("/etc/atom-restore"))

    def test_nothing_to_choose_asks_nothing(self):
        self.runner = FakeRunner(rules(send_timer=(0, "enabled\n", ""), check_timer=(0, "enabled\n", "")))
        code, out = self.run_cmd()  # no terminal, and nothing is asked
        self.assertEqual(code, 0)
        self.assertNotIn("choices:", out)
        self.assertIn("installing:", out)

    def test_the_second_run_says_so_and_writes_nothing(self):
        self.run_cmd(answers=[""])
        _, out = self.run_cmd(answers=[""])
        self.assertNotIn("  wrote ", out)
        self.assertIn("nothing is missing", out)

    def test_options(self):
        args = cli.build_parser().parse_args(["install", "--enable-timers", "--keep-btrbk-timer", "--yes"])
        self.assertTrue(args.enable_timers and args.keep_btrbk_timer and args.yes)
        self.assertIs(args.profile, cli.INSTALL)


if __name__ == "__main__":
    unittest.main()


class WhichBuildTests(World):
    """ADR-0143: the plan says which build is put in place of which."""

    def built(self, path, commit):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("__main__.py", "")
            z.writestr("smartsnap/build.json", json.dumps({"commit": commit, "date": "2026-12-14", "changes": False}))
        return path

    def said(self, src, kind="modified"):
        return install._which_build(self.ctx(), src, kind)

    def test_each_of_the_four_cases(self):
        installed = self.path(render.INSTALL_BIN)
        new = self.built(self.path("/src/build/atom-restore"), "bbbbbbb")
        self.assertEqual(self.said(new, "new"), "program: bbbbbbb, 2026-12-14, not installed yet")
        self.built(installed, "aaaaaaa")
        self.assertEqual(self.said(new), "program: the installed aaaaaaa, 2026-12-14 is replaced by bbbbbbb, 2026-12-14")
        self.assertEqual(self.said(new, "unchanged"), "program: bbbbbbb, 2026-12-14, the same file as the installed one")
        said = self.said(installed, "unchanged")
        self.assertIn("this is the installed file itself (aaaaaaa, 2026-12-14)", said)
        self.assertIn("sudo build/atom-restore install", said)
