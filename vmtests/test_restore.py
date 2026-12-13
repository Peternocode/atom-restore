"""`restore system` end to end so far (spec E.20, E.21): phases A, B and C (C4 run by hand as printed, then T-chain) of a populated source
VM, restored onto a fresh overlay of the base image from the shared backup disk. Grows into T-full.

    python3 tools/build.py && python3 -m unittest discover -s vmtests -p test_restore.py -v      (about 12 minutes)
"""
import gzip
import json
import os
import unittest

import scenario as sc
import tdiff
import vm

DISK = "restore-disk"
FRESH_FAILED = ["nvidia-cdi-refresh.path", "nvidia-cdi-refresh.service"]  # every boot of the fresh system (E.19)


def mislabelled(v, *roots):
    """What `restorecon` would relabel, one line each; of the home of the user and /etc when no root is given."""
    return set(sc.sh(v, "restorecon -n -v -R %s" % " ".join(roots or (sc.HOME, "/etc"))).stdout.splitlines())


class RestoreTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = sc.cached_source()  # built once, then reused (E.20)
        cls.source, cls.whole = source.final, source
        vm.backup_overlay(DISK, source.disk)

    @classmethod
    def tearDownClass(cls):
        vm.VM(name="restore-dst", backup=DISK).discard_backup()

    def test_phases_a_and_b(self):
        # what the checks below restore is in the source, so that none passes for want of it (ADR-0090)
        self.assertEqual(sc.missing(self.whole, var=["lib/flatpak/repo", "lib/vmtest-ids/state", "usrlocal/bin/hello.sh"],
                                    flatpaks=["org.kde.kcalc", "org.example.Hello"]), [])
        t = sc.Timer()
        with vm.VM(name="restore-dst", backup=DISK) as v:
            t.lap("boot of the target")
            sc.prepare_target(v)
            fresh = sc.pool_trees(v)  # T-diff: the fresh system, before the restore
            fresh_diff = sc.sh(v, "ostree admin config-diff").stdout
            fresh_labels = mislabelled(v)  # an image has its own: Bazzite 45 in Steam's fonts, crypto-policies
            sc.open_disk(v)
            t.lap("prepare the target, its manifests, open the disk")
            out = sc.restore(v, sc.A_ANSWERS, extra=["--no-reboot"]).stdout  # the pool, the copy (A0), phase A, no reboot yet
            t.lap("restore: pool and phase A")
            self.assertIn("A0  keep the system as it is now", out)
            self.assertIn("A5  add kernel arguments: vmtest.test=1", out)
            self.assertIn("Reboot now, then run the same command again", out)
            self.assertTrue(out.rstrip().endswith("exit=0"), out)

            v.reboot()
            sc.open_disk(v)
            t.lap("reboot after A")
            # home, the identity (the same hardware: kept by default, ADR-0061), /etc, var
            out = sc.restore(v, sc.B_ANSWERS, extra=["--no-reboot"]).stdout
            t.lap("restore: phase B (home, /etc, var)")
            self.assertIn("B5  exchange", out)
            self.assertTrue(out.rstrip().endswith("exit=0"), out)
            self.check_etc_plan(out)
            self.check_etc(v)
            self.check_var_plan(out)
            t.lap("checks of the plans and /etc")

            self.assertIn("Reboot now, then run the same command again", out)  # B9
            entry = sc.way_back(out)[1]  # said before this restart

            v.reboot()
            sc.open_disk(v)
            t.lap("reboot after B9")
            out = sc.restore(v, []).stdout  # phase C: C1 (C2 has nothing to do: the backup's lib/flatpak came)
            t.lap("restore: phase C")
            self.assertTrue(out.rstrip().endswith("exit=0"), out)
            self.assertIn("C1  relabel the var of the backup: restorecon -R -x /var", out)
            self.assertIn("Report (7.7, C5):", out)
            way_back = sc.way_back(out)[0]  # as printed at the end (C6)
            outcome = json.loads(sc.sh(v, "cat %s/.atom-restore-restore/outcome.json" % sc.POOL).stdout)
            self.assertEqual([(c["name"], c["passed"]) for c in outcome["checks"]],
                             [("graphical login", True), ("failed units", True), ("home", True)], outcome)
            self.assertEqual(outcome["booted"], outcome["expected"])
            deployments = json.loads(sc.sh(v, "rpm-ostree status --json").stdout)["deployments"]
            self.assertEqual([d["pinned"] for d in deployments if d["id"] == outcome["copy"]], [True])  # A0
            state = json.loads(sc.sh(v, "cat %s/.atom-restore-restore/state.json" % sc.POOL).stdout)
            self.assertEqual(state["steps"]["B9"]["verified"], "home and var are the restored subvolumes")
            self.assertEqual(state["steps"]["C2"]["skipped"], "nothing to do")
            self.assertEqual(sc.sh(v, "restorecon -n -v -R /var/usrlocal /var/lib/flatpak /var/lib/vmtest-ids").stdout, "")
            self.assertIn("  sudo atom-restore disk adopt /dev/vdb\n", out.replace("\r", ""))
            self.check_tdiff(v, fresh, fresh_diff)
            t.lap("T-diff")

            # C4 by hand, as printed; then T-chain: the first send after the restore is incremental for home and for
            # var, whose received snapshot is the parent (7.5)
            t.lap("checks after phase C")
            sc.sh(v, "%s/atom-restore/atom-restore install --enable-timers --yes" % sc.MOUNT)
            sc.sh(v, "umount %s && cryptsetup close %s" % (sc.MOUNT, sc.MAPPER))
            sc.sh(v, "umask 077 && printf %%s %s > /root/backup-pass" % sc.shlex.quote(sc.PASSPHRASE))
            out = sc.on_terminal(v, ["atom-restore", "disk", "adopt", "/dev/vdb", "--passphrase-file", "/root/backup-pass"],
                                 [("type the name of the disk", "vm-disk")]).stdout
            self.assertTrue(out.rstrip().endswith("exit=0"), out)
            self.assertIn("adopted vm-disk", out)
            slots = sc.sh(v, "cryptsetup luksDump /dev/vdb | sed -n '/^Keyslots:/,/^Tokens:/p' | grep -c '^  [0-9]*: luks2'").stdout
            self.assertEqual(slots.strip(), "2")  # the passphrase and this machine's key, the lost one gone
            t.lap("install, disk adopt")
            out = sc.sh(v, "atom-restore send").stdout
            t.lap("send")
            self.assertRegex(out, r">>> \S*/bazzite_home/home\.\d{8}T\d{4}")  # incremental: T-chain
            self.assertRegex(out, r">>> \S*/bazzite_var/var\.\d{8}T\d{4}")  # incremental too, as 7.5 says
            self.assertIn("vmtest.test=1", sc.sh(v, "cat /proc/cmdline").stdout.split())
            got = sc.manifest(v, sc.HOME)
            t.lap("manifest of the target")
            self.assertEqual(sc.compare(self.source, got, skip=(".cache", "VMs")), [])
            for sub in (".cache", "VMs"):  # B4, and the last part of T-exclude-guard
                self.assertTrue(got[sub]["subvolume"], sub)
                self.assertEqual(sorted(p for p in got if p.startswith(sub + "/")), [sub + "/NOT-BACKED-UP.txt"])
            self.assertEqual(mislabelled(v, sc.HOME) - fresh_labels, set())  # every label as the policy says
            subvols = sc.sh(v, "btrfs subvolume list %s" % sc.POOL).stdout
            self.assertRegex(subvols, r"path home\.before-restore\.\d{8}T\d{6}[+-]\d{4}\n")
            self.assertRegex(subvols, r"path _btrbk_snap/home\.\d{8}T\d{4}\n")  # the parent of the next send (3.4)
            failed = sc.sh(v, "systemctl --failed --no-legend --plain").stdout
            self.assertEqual(sorted(line.split()[0] for line in failed.splitlines() if line.strip()), FRESH_FAILED)
            # after the reboot the transferred /etc is in effect and labelled as the policy says
            self.assertEqual(sc.sh(v, "sysctl -n vm.swappiness").stdout.strip(), "30")
            self.assertEqual(mislabelled(v, "/etc") - fresh_labels, set())
            self.check_var(v)
            t.lap("the remaining checks")
            self.check_return(v, entry, way_back, fresh_diff)
            t.lap("the way back")
            t.done()

    def check_return(self, v, entry, way_back, fresh_diff):
        """Rules 1 and 2 of ADR-0106: the lines the program printed, followed. The entry it named before the last
        restart is taken in the boot menu with the keyboard, then its commands run as printed; the system is then the
        one of before the restore: its /etc, its var, its home."""
        self.assertEqual(len(way_back), 3, way_back)
        restored = ("/etc/sysctl.d/90-vmtest-test.conf", "/var/usrlocal/bin/hello.sh", sc.HOME + "/Documents/note.txt")
        v.reboot_to_entry(entry)
        booted = [d for d in json.loads(sc.sh(v, "rpm-ostree status --json").stdout)["deployments"] if d["booted"]]
        self.assertEqual([d["pinned"] for d in booted], [True])
        self.assertEqual(sc.sh(v, "test -e %s && echo there; true" % restored[0]).stdout, "")  # /etc came back
        for command in way_back:
            sc.sh(v, command)
        v.reboot()
        for path in restored:
            self.assertEqual(sc.sh(v, "test -e %s && echo there; true" % path).stdout, "", path)
        # /etc as before the restore, but for the line of the pool and the file it replaced: written before the copy
        now = set(sc.sh(v, "ostree admin config-diff").stdout.split("\n"))
        other = now ^ set(fresh_diff.split("\n"))
        self.assertEqual([x for x in sorted(other) if x != "M    fstab" and "fstab.before-restore." not in x
                          and "atom-restore-restore.desktop" not in x], [])  # the copy of A0 inherits the entry (ADR-0118)
        failed = sc.sh(v, "systemctl --failed --no-legend --plain").stdout
        self.assertEqual(sorted(line.split()[0] for line in failed.splitlines() if line.strip()), FRESH_FAILED)
        self.assertEqual(sc.sh(v, "systemctl is-active graphical.target").stdout.strip(), "active")

    @staticmethod
    def policy_labels(v, asked):
        """{(tree, path): the context `matchpathcon` gives the path on the running system}."""
        if not asked:
            return {}
        roots = {"var": "/var", "etc": "/etc"}
        paths = [os.path.join(roots[tree], p) for tree, p in asked]
        out = sc.sh(v, "matchpathcon %s" % " ".join(sc.shlex.quote(p) for p in paths), check=False).stdout
        got = dict(line.rsplit("\t", 1) for line in out.splitlines() if "\t" in line)  # path<TAB>context
        return {key: got.get(path, "").strip() for key, path in zip(asked, paths)}

    def check_tdiff(self, v, fresh, fresh_diff):
        """T-diff (9.2, E.20, ADR-0088): the restored system against the backup, by the recipe of standard tools,
        each difference explained by the list that the backup carries, by a step of the restore or by the noise; then the kernel arguments,
        the accounts and the image. The identity is kept (the same hardware), so `same machine` holds."""
        noise = tdiff.load_noise()
        rules = json.loads(sc.sh(v, "cat %s/atom-restore/differences.json" % sc.MOUNT).stdout)["rules"]
        restored = sc.pool_trees(v)
        with gzip.open(os.path.join(vm.vm_dir(), "tdiff-run.json.gz"), "wt", encoding="utf-8") as fh:  # to look again
            json.dump({"fresh": fresh, "restored": restored, "fresh_diff": fresh_diff, "rules": rules}, fh)
        parsed = {tree: tuple(tdiff.parse(m[tree]) for m in (self.whole.tdiff, fresh, restored)) for tree in tdiff.TREES}
        conditions = {"same machine": True,
                      "when": tdiff.etc_conditions(self.whole.etc_diff, fresh_diff, parsed["etc"][0], parsed["etc"][1])}
        # the policy's label of each entry whose label alone differs: asked of the VM, not taken from the restore
        asked = [(tree, p) for tree, (src, _f, res) in parsed.items() if tree in tdiff.RELABEL
                 for p in src if tdiff.label_only(src[p], res.get(p))]
        conditions["policy label"] = self.policy_labels(v, asked)
        lines = tdiff.check(parsed, rules, noise, conditions, tdiff.STEPS, tdiff.RELABEL)
        report = os.path.join(vm.vm_dir(), "tdiff-report.txt")
        with open(report, "w", encoding="utf-8") as fh:
            fh.write(tdiff.text(lines) + "\n\nrules not observed: %s\n" % ", ".join(tdiff.unobserved(parsed, rules, conditions)))
        # the kernel arguments of the source are here, but those of this installation (the rules of `kargs`)
        kept = {r for x in rules if x["what"] == "kargs" for r in x["paths"]}
        here = set(sc.sh(v, "cat /proc/cmdline").stdout.split())
        missing = [a for a in self.whole.facts["kargs"].split() if a.split("=", 1)[0] not in kept and a not in here]
        names = lambda text: {line.split(":", 1)[0] for line in text.splitlines() if line}  # noqa: E731
        accounts = sorted(names(self.whole.facts["passwd"]) - names(sc.sh(v, "getent passwd").stdout))
        groups = sorted(names(self.whole.facts["group"]) - names(sc.sh(v, "getent group").stdout))
        image = sc.facts(v)["image"]
        with open(report, "a", encoding="utf-8") as fh:
            fh.write("kernel arguments missing: %s\naccounts missing: %s\ngroups missing: %s\nimage: %s (source: %s)\n"
                     % (missing, accounts, groups, image.strip(), self.whole.facts["image"].strip()))
        self.assertEqual((lines[:200], len(lines), missing, accounts, groups, image),
                         ([], 0, [], [], [], self.whole.facts["image"]), "the whole report: %s" % report)

    def check_var_plan(self, out):
        """T-var (7.5): the backup's var whole, this system's rows, the shifted account."""
        text = out.replace("\r", "")
        self.assertRegex(text, r"the backup's var, whole \([\d.]+ GiB\), except what this system keeps:")
        self.assertIn("the state of systemd: lib/systemd", text)
        self.assertNotIn("the pairings of this computer's hardware", text)  # the identity kept: the backup's
        self.assertIn("3 entries of user vmtest-ids: 701 here, was 700", text)  # the root-owned file is not one
        self.assertIn("4 entries of group vmtest-ids: 701 here, was 700", text)

    def check_var(self, v):
        """T-var and T-ids after the reboot: the taken directories are in the running var, the shifted account's
        files have its number here, the rest of var is the fresh one, the old var is kept."""
        self.assertEqual(sc.sh(v, "/var/usrlocal/bin/hello.sh").stdout.strip(), "hello from the backup")
        owners = sc.sh(v, "cd /var/lib/vmtest-ids && stat -c '%n %u:%g' . sub state sub/root-owned").stdout
        self.assertEqual(owners.split("\n")[:4], [". 701:701", "sub 701:701", "state 701:701", "sub/root-owned 0:701"])
        self.assertEqual(sc.sh(v, "test -d /var/lib/flatpak/repo && echo ok").stdout.strip(), "ok")
        subvols = sc.sh(v, "btrfs subvolume list %s" % sc.POOL).stdout
        self.assertRegex(subvols, r"path var\.before-restore\.\d{8}T\d{6}[+-]\d{4}\n")

    def check_etc_plan(self, out):
        """T-etc, the plan (7.6): what is taken, the profile of both systems kept with its DNS shown and the psk
        hidden (ADR-0065), the rules and D; the identity kept by default on the same hardware (ADR-0061)."""
        text = out.replace("\r", "")
        self.assertRegex(text, r"take  hostname: the identity of the backup is kept")
        for path in ("sudoers.d/90-vmtest-test", "sysctl.d/90-vmtest-test.conf",
                     "udev/rules.d/90-vmtest-test.rules", "vmtest-test.d/a.conf", "vmtest-test.d/sub/b.conf"):
            self.assertIn("take  %s: the old system changed it" % path, text)
        self.assertIn("keep  locale.conf: written by both systems; this system's is kept", text)
        self.assertIn("keep  NetworkManager/system-connections/vmtest-test.nmconnection: written by both systems", text)
        self.assertIn("ipv4.dns: 8.8.4.4; → (not set)", text)
        self.assertIn("wifi-security.psk: <hidden> → <hidden>", text)
        self.assertNotIn("secret-psk", text)
        self.assertRegex(text, r"not transferred by the list of differences \(.*install- or machine-bound \d+")
        self.assertIn("deleted on the old system and not here either:", text)

    def check_etc(self, v):
        """T-etc, the files on the target: content, mode, owner; the kept profile; the identity of the source;
        the rules untouched; the reference."""
        stat = lambda p: sc.sh(v, "stat -c '%%a %%U:%%G' %s" % p).stdout.strip()  # noqa: E731
        self.assertEqual(stat("/etc/sudoers.d/90-vmtest-test"), "440 root:root")
        self.assertEqual(sc.sh(v, "visudo -c -q; echo $?").stdout.strip(), "0")
        self.assertEqual(stat("/etc/vmtest-test.d"), "750 root:root")
        self.assertEqual(stat("/etc/vmtest-test.d/a.conf"), "640 root:root")
        self.assertEqual(sc.sh(v, "cat /etc/vmtest-test.d/sub/b.conf").stdout, "b = 2\n")
        self.assertNotIn("LANG=en_GB.UTF-8", sc.sh(v, "cat /etc/locale.conf").stdout)  # written by both: kept
        profile = sc.sh(v, "cat '/etc/NetworkManager/system-connections/vmtest-test.nmconnection'").stdout
        self.assertIn("psk=target-secret-psk", profile)
        self.assertNotIn("8.8.4.4", profile)
        self.assertEqual(sc.sh(v, "cat /etc/hostname").stdout.strip(), "vmtest-source")
        # atom-restore's own generated files wait for C4 (7.6); its config.json is taken
        self.assertEqual(sc.sh(v, "find /etc/systemd/system -name 'atom-restore-*'").stdout, "")  # units and their links
        self.assertFalse(sc.sh(v, "test -e /etc/udev/rules.d/90-atom-restore.rules", check=False).returncode == 0)
        self.assertTrue(json.loads(sc.sh(v, "cat /etc/atom-restore/config.json").stdout)["target"])
        self.assertIn("'/srv/vmtest-test(/.*)?'", sc.sh(v, "semanage export").stdout)  # B6.selinux (7.6)
        sums = json.loads(sc.sh(v, "cat %s/.atom-restore-restore/fresh-etc/sums.json" % sc.POOL).stdout)
        self.assertIn("locale.conf", sums)  # in the old diff and on the fresh system: in the reference
        self.assertNotIn("sudoers.d/90-vmtest-test", sums)  # not on the fresh system: nothing to keep a copy of


if __name__ == "__main__":
    unittest.main()
