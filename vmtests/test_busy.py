"""T-busy (spec 9.2): the restore and a change the system makes by itself (spec 10.4 steps 1 and 4, E.21, ADR-0112).

Every tool built on libostree (rpm-ostree, `ostree admin`, bootc) holds an open-file-description lock on
`/sysroot/ostree/lock` while it changes the system; the restore asks for it. An update cannot be made in the VM (no
network, E.15), so a process holds the lock the way libostree does, for a while: the restore says it waits, waits to
the end, and goes on to A0. (A real `rpm-ostree kargs` in its place was also waited for, by hand, on 2026-12-06; but it
ends with a deployment staged for the next boot, which the restore refuses by A0, and the moment is not fixed.)

    python3 tools/build.py && python3 -m unittest discover -s vmtests -p test_busy.py -v      (about 5 minutes)
"""
import unittest

import scenario as sc
import vm

DISK = "busy-disk"
UNIT = "vmtest-lock-holder"
HOLD = 120  # seconds: longer than the restore needs to reach A0, which is not the same every time


class BusyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        vm.backup_overlay(DISK, sc.cached_source().disk)

    @classmethod
    def tearDownClass(cls):
        vm.VM(name="busy-dst", backup=DISK).discard_backup()

    def test_the_restore_waits_for_the_lock_of_the_tools(self):
        with vm.VM(name="busy-dst", backup=DISK) as v:
            sc.prepare_target(v)
            sc.open_disk(v)
            sc.sh(v, "cat > /root/hold.py <<'PY'\n"
                     "import fcntl, os, struct, time\n"
                     "fd = os.open('/sysroot/ostree/lock', os.O_RDWR | os.O_CREAT)\n"
                     "fcntl.fcntl(fd, fcntl.F_OFD_SETLKW, struct.pack('hh4xqqi4x', fcntl.F_WRLCK, 0, 0, 0, 0))\n"
                     "time.sleep(%d)\n"
                     "PY" % HOLD)
            sc.sh(v, "systemd-run --unit=%s --no-block unshare -m sh -c "
                     "'mount -o remount,rw /sysroot && python3 /root/hold.py'" % UNIT)
            held = sc.sh(v, "sleep 5; lslocks -n -o COMMAND,PATH | grep -c /sysroot/ostree/lock || true").stdout
            self.assertEqual(held.strip(), "1")
            out = sc.restore(v, sc.A_ANSWERS + [(sc.Q_REBOOT, "n")]).stdout
            self.assertIn("The system is making a change of its own (python3", out, out)
            self.assertLess(out.index("making a change of its own"), out.index("A0  keep the system"))
            self.assertIn("Reboot now, then run the same command again", out)  # the restore went on to the end of A
            self.assertTrue(out.rstrip().endswith("exit=0"), out)


if __name__ == "__main__":
    unittest.main()
