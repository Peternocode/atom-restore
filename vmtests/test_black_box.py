"""The black box (ADR-0117, ADR-0126, E.21): a restore with the key `volume` of the table `blackbox` set to `on` copies
the history of the run (`state.json`, `run.log`, `outcome.json`, the difference files) to the volume with the label
`atom-box`, a third virtual disk that is FAT (the program never formats it, and the file system
is not the pool's). The copy is there before the reboot of phase A, the volume is unmounted after each run (the
program mounted it), the three runs of one restore share one folder, and after the system disk is replaced by a fresh
one the history is still on the volume.

The setting is the one a person makes on the old machine before `send` (`config set blackbox.volume on`); the cached
source was built without it, so the test makes the same change in the copy of the configuration that the backup disk
holds (an overlay: the cache is not touched). The refusals (two labelled volumes, a read-only or full volume) are
unit tests: a VM adds nothing to them.

    python3 tools/build.py && python3 -m unittest discover -s vmtests -p test_black_box.py -v      (about 10 minutes)
"""
import json
import shlex
import unittest

import scenario as sc
import vm

DISK = "blackbox-disk"
BOX = "blackbox-box"
LABEL = "atom-box"
AT = "/run/atom-restore-blackbox"
BOX_DEVICE = "/dev/disk/by-id/virtio-atom-restore-box"
AUTOSTART = "/etc/xdg/autostart/atom-restore-restore.desktop"
COPY = sc.POOL + "/.atom-restore-restore/atom-restore"
PASS = ["--passphrase-file", "/root/backup-pass"]
CONFIG = sc.MOUNT + "/atom-restore/config.json"


class BlackBoxTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = sc.cached_source("small")
        vm.backup_overlay(DISK, cls.source.disk)

    @classmethod
    def tearDownClass(cls):
        v = vm.VM(name="box-dst", backup=DISK, box=BOX)
        v.discard_backup()
        v.discard_box()

    def history(self, text):
        """(command, phase) of each line of a `history.jsonl` (ADR-0146)."""
        rows = [json.loads(line) for line in text.splitlines()]
        return rows, [(r["ATOM_RESTORE_COMMAND"], r["ATOM_RESTORE_PHASE"]) for r in rows]

    def entry_command(self, v):
        text = sc.sh(v, "cat %s" % AUTOSTART).stdout
        exec_line = next(line for line in text.splitlines() if line.startswith("Exec="))
        return shlex.split(exec_line[len("Exec="):])[2:]

    def unmounted(self, v):
        """The program mounted the volume, so it unmounted it."""
        self.assertNotEqual(sc.sh(v, "findmnt %s" % AT, check=False).returncode, 0)

    def runs(self, v):
        """The folders of the runs on the volume, read the way a person would: mounted read-only by the label."""
        sc.sh(v, "mkdir -p /mnt/look && mount -o ro LABEL=%s /mnt/look" % LABEL)
        try:
            return sc.sh(v, "cd /mnt/look/atom-restore-blackbox && ls -d */ | tr -d /").stdout.split()
        finally:
            sc.sh(v, "umount /mnt/look", check=False)

    def read(self, v, run, name):
        sc.sh(v, "mkdir -p /mnt/look && mount -o ro LABEL=%s /mnt/look" % LABEL)
        try:
            return sc.sh(v, "cat /mnt/look/atom-restore-blackbox/%s/%s" % (run, name)).stdout
        finally:
            sc.sh(v, "umount /mnt/look", check=False)

    def test_the_history_is_on_the_volume_before_each_reboot_and_after_the_system_disk_is_replaced(self):
        self.assertEqual(sc.missing(self.source, home=["Documents/after-savepoint.txt"], flatpaks=["org.example.Hello"]), [])
        t = sc.Timer()
        with vm.VM(name="box-dst", backup=DISK, box=BOX) as v:
            sc.prepare_target(v)
            sc.sh(v, "umask 077 && printf %%s %s > /root/backup-pass" % shlex.quote(sc.PASSPHRASE))
            # the volume: FAT as a stick usually comes, with the label (the person's own step)
            sc.sh(v, "mkfs.vfat -n %s %s" % (LABEL, BOX_DEVICE))
            self.unmounted(v)
            # the setting of the old machine, in the copy of the configuration on the backup disk
            sc.open_disk(v)
            # what the `send` of the old machine put on the disk (ADR-0146): its own end entry is for the next send
            _, sent = self.history(sc.sh(v, "cat %s/atom-restore/history.jsonl" % sc.MOUNT).stdout)
            self.assertIn(("send", "start"), sent)
            sc.sh(v, "python3 -I -c %s" % shlex.quote(
                "import json; p=%r; c=json.load(open(p)); c['blackbox']={'volume':'on'}; json.dump(c, open(p,'w'))" % CONFIG))
            sc.sh(v, "install -m 0755 %s/atom-restore/atom-restore /root/atom-restore && umount %s && cryptsetup close %s"
                  % (sc.MOUNT, sc.MOUNT, sc.MAPPER))
            t.lap("prepare the target and the volume")

            before = v.boot_id()
            out = sc.on_terminal(v, ["/root/atom-restore", "restore", "system", "--device", "/dev/vdb"] + PASS + ["--reboot"],
                                 sc.A_ANSWERS).stdout
            self.assertIn("Black box: the history of this run is copied to %s" % AT, out)
            self.assertIn("Rebooting.", out)
            v.wait_boot(before)
            t.lap("phase A, the reboot by itself")

            # the copy made before the reboot survived it; the program mounted the volume, so it left it unmounted
            self.unmounted(v)
            runs = self.runs(v)
            self.assertEqual(len(runs), 1, runs)
            run = runs[0]
            state = json.loads(self.read(v, run, "state.json"))
            self.assertEqual(state["reboot"]["after"], "A")
            self.assertIn("A5", self.read(v, run, "run.log"))

            before = v.boot_id()
            out = sc.on_terminal(v, self.entry_command(v) + PASS + ["--var-keep", "lib/flatpak"], sc.B_ANSWERS).stdout
            self.assertIn("Black box: the history of this run is copied to %s" % AT, out)
            v.wait_boot(before)
            t.lap("phase B, the reboot by itself")
            self.unmounted(v)
            self.assertEqual(self.runs(v), [run])  # the continued run writes to the same folder
            self.assertEqual(json.loads(self.read(v, run, "state.json"))["reboot"]["after"], "B")

            sc.local_flatpak(v)
            out = sc.on_terminal(v, self.entry_command(v) + PASS, []).stdout
            self.assertTrue(out.rstrip().endswith("exit=0"), out)
            t.lap("phase C")
            self.unmounted(v)
            self.assertEqual(self.runs(v), [run])
            outcome = json.loads(self.read(v, run, "outcome.json"))
            self.assertTrue(outcome, outcome)
            log = self.read(v, run, "run.log")
            self.assertGreaterEqual(log.count("=== "), 3, log)  # one header per run: A, B, C
            self.assertNotIn(sc.PASSPHRASE, log)
            # the history: the entries of phase A stayed although phase B replaced `var`, and no entry twice
            text = self.read(v, run, "history.jsonl")
            rows, entries = self.history(text)
            self.assertGreaterEqual(entries.count(("restore system", "start")), 3, entries)
            self.assertEqual(len({r["__CURSOR"] for r in rows}), len(rows))
            self.assertTrue(any(r.get("ATOM_RESTORE_BACKUP") for r in rows), entries)
            self.assertNotIn(sc.PASSPHRASE, text)
            # the history of the commands beside the folders of the runs, written after each entry (ADR-0147)
            _, at_root = self.history(self.read(v, ".", "history.jsonl"))
            self.assertIn(("restore system", "end"), at_root)

        # the system disk is replaced: a fresh system, the same volume
        with vm.VM(name="box-new", box=BOX) as w:
            self.assertEqual(self.runs(w), [run])
            self.assertEqual(json.loads(self.read(w, run, "outcome.json")), outcome)
        t.lap("a fresh system disk, the same volume")
        t.done()


if __name__ == "__main__":
    unittest.main()
