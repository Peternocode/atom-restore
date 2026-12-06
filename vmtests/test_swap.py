"""T-swap (spec 9.2, Q4): exchange the names of the mounted `home` and `var` with `mv -T --exchange`; the
running system keeps its subvolumes, and the next boot mounts the new ones.

    python3 -m unittest discover -s vmtests -p test_swap.py -v
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import vm  # noqa: E402

POOL = "/run/tswap"  # on tmpfs: a mount point inside `var` would itself be exchanged
MARK = "TSWAP-MARK"


def subvolume_id(v, path):
    out = v.ssh("btrfs subvolume show %s" % path).stdout
    return int(next(line.split(":")[1] for line in out.splitlines() if line.strip().startswith("Subvolume ID")))


def failed_units(v):
    out = v.ssh("systemctl --failed --no-legend --plain").stdout
    return sorted(line.split()[0] for line in out.splitlines() if line.strip())


class SwapTest(unittest.TestCase):
    def test_exchange_mounted_home_and_var(self):
        with vm.VM(name="tswap") as v:
            v.ssh("mkdir -p {p} && mount -o subvolid=5 $(findmnt -n -o SOURCE --nofsroot /sysroot) {p}".format(p=POOL))
            failed_at_start = failed_units(v)  # what this base fails by itself on a boot (E.19): not the same on every base
            old, new = {}, {}
            for sv in ("home", "var"):
                old[sv] = subvolume_id(v, "%s/%s" % (POOL, sv))
                v.ssh("btrfs subvolume snapshot {p}/{s} {p}/{s}.restored && echo {s} > {p}/{s}.restored/{m}"
                      .format(p=POOL, s=sv, m=MARK))
                new[sv] = subvolume_id(v, "%s/%s.restored" % (POOL, sv))
            for sv in ("home", "var"):
                v.ssh("mv -T --exchange {p}/{s}.restored {p}/{s}".format(p=POOL, s=sv))
            v.ssh("sync -f %s" % POOL)
            for sv in ("home", "var"):
                self.assertEqual(subvolume_id(v, "%s/%s" % (POOL, sv)), new[sv], sv + ": the name points to the new one")
                self.assertEqual(subvolume_id(v, "%s/%s.restored" % (POOL, sv)), old[sv], sv + ": the old one moved")
            # the running system still has the subvolumes it mounted
            self.assertNotEqual(v.ssh("test -e /var/home/%s" % MARK, check=False).returncode, 0)
            self.assertNotEqual(v.ssh("test -e /var/%s" % MARK, check=False).returncode, 0)

            v.reboot()

            self.assertEqual(v.ssh("cat /var/home/%s /var/%s" % (MARK, MARK)).stdout.split(), ["home", "var"])
            for mountpoint, sv in (("/var/home", "home"), ("/var", "var")):
                opts = v.ssh("findmnt -n -o OPTIONS %s" % mountpoint).stdout
                self.assertIn("subvolid=%d" % new[sv], opts, mountpoint)
            self.assertEqual(failed_units(v), failed_at_start)  # the swap broke no unit that a fresh boot has not


if __name__ == "__main__":
    unittest.main()
