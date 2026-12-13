"""What the tools say and do when a file system fills during a write (ADR-0129, E.20 row "full pool"): a `btrfs send |
btrfs receive` into a small file system, then the delete of the unfinished subvolume on the full file system, as
`progress.clear_unfinished` does it. Only the tools of the system are used; the text is checked against
`runner.NO_SPACE`, the one the program looks for.

    python3 -m unittest discover -s vmtests -p test_no_space.py -v      (about 3 minutes)
"""
import unittest

import scenario as sc
import vm
from smartsnap import runner

MOUNT = "/mnt/small"
SOURCE = "/var/tmp/src"


class NoSpaceTest(unittest.TestCase):
    def test_a_receive_into_a_full_file_system_says_so_and_the_unfinished_subvolume_can_be_deleted(self):
        with vm.VM(name="nospace") as v:
            t = sc.Timer()
            sc.sh(v, "truncate -s 300M /var/tmp/small.img && mkfs.btrfs -q /var/tmp/small.img && mkdir -p %s && "
                  "mount -o loop /var/tmp/small.img %s" % (MOUNT, MOUNT))
            sc.sh(v, "btrfs subvolume create %s && dd if=/dev/urandom of=%s/data bs=1M count=400 status=none && "
                  "btrfs subvolume snapshot -r %s %s/snap" % (SOURCE, SOURCE, SOURCE, SOURCE))
            t.lap("prepared")
            res = sc.sh(v, "set -o pipefail; btrfs send %s/snap | btrfs receive %s" % (SOURCE, MOUNT), check=False)
            print("receive:", res.returncode, res.stdout[-300:], res.stderr[-400:])
            self.assertNotEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertIn(runner.NO_SPACE, res.stdout + res.stderr)
            listed = sc.sh(v, "btrfs subvolume list %s" % MOUNT).stdout
            print("left:", listed)
            self.assertIn("snap", listed)  # the unfinished subvolume is there, as the program expects
            res = sc.sh(v, "btrfs subvolume delete %s/snap" % MOUNT, check=False)
            print("delete:", res.returncode, res.stdout, res.stderr)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertNotIn("snap", sc.sh(v, "btrfs subvolume list %s" % MOUNT).stdout)
            t.lap("receive and delete")
            t.done()


if __name__ == "__main__":
    unittest.main()
