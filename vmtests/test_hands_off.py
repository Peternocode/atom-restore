"""T-hands-off (spec 9.2): work on the backup disk by hand while atom-restore is installed and its disk enrolled.

The backup disk has a partition here (on the development machine the LUKS container is a partition too), so that
`parted resizepart` has something to resize. One VM, three cases, in order:
(1) masked with the recipe of 9.2, then the disk "plugged in" (a udev add event) and the timer coming due: no
    `send` runs, no unit fails; masking only the service lets the timer fail, which is why the recipe stops it too;
(2) not masked, `parted resizepart` on the attached disk: only `change` events arrive, and `send` does not start;
(3) the disk opened by hand under another name and mounted, then `send`: it refuses, names the mapping, changes
    nothing.

    python3 tools/build.py && python3 -m unittest discover -s vmtests -p test_hands_off.py -v
"""
import json
import sys
import unittest

import scenario as sc
import vm

PART = "/dev/vdb1"
UNIT = "atom-restore-send.service"
EVENTS = "/run/hands-off-udev.txt"
TIMER_NOW = "/run/systemd/system/atom-restore-send.timer.d/hands-off.conf"
# 9.2 T-hands-off: before and after the work on the disk
HANDS_OFF = "systemctl stop atom-restore-send.timer && systemctl mask --runtime atom-restore-send.service atom-restore-send.timer"
HANDS_ON = "systemctl unmask --runtime atom-restore-send.service atom-restore-send.timer && systemctl start atom-restore-send.timer"


def invocation(v):
    """The id of the last start of the send service, empty when it never started: a start changes it."""
    return sc.sh(v, "systemctl show -P InvocationID %s" % UNIT).stdout.strip()


def wait_inactive(v, seconds=1800):
    sc.sh(v, "timeout %d sh -c 'while systemctl -q is-active %s || systemctl -q is-activating %s; do sleep 2; done'"
          % (seconds, UNIT, UNIT))


def failed_units(v):
    out = sc.sh(v, "systemctl --failed --no-legend --plain").stdout
    return sorted(line.split()[0] for line in out.splitlines() if line.strip())


def watch_udev(v):
    sc.sh(v, "systemd-run --unit=hands-off-udev sh -c 'exec udevadm monitor --udev --property "
             "--subsystem-match=block > %s'" % EVENTS)
    sc.sh(v, "sleep 1")


def udev_events(v):
    """[(ACTION, DEVNAME, ID_FS_TYPE)] that udev processed while it was watched."""
    sc.sh(v, "udevadm settle; sleep 3; systemctl stop hands-off-udev")
    events, current = [], {}
    for line in sc.sh(v, "cat %s" % EVENTS).stdout.splitlines() + [""]:
        if not line.strip():
            if "ACTION" in current:
                events.append((current["ACTION"], current.get("DEVNAME"), current.get("ID_FS_TYPE")))
            current = {}
        elif "=" in line:
            key, value = line.split("=", 1)
            current[key] = value
    return events


class HandsOffTest(unittest.TestCase):
    def test_hands_off(self):
        facts = {}
        with vm.VM(name="hands-off") as v:
            sc.prepare_source(v)
            # the image's updater fails without the network, at a time of its own: it would change the failed units compared below
            sc.sh(v, "systemctl disable --now uupd.timer && systemctl stop uupd.service && systemctl reset-failed")
            sc.sh(v, "parted -s /dev/vdb mklabel gpt mkpart backup 1MiB 60%")
            sc.sh(v, "udevadm settle")
            sc.enroll(v, PART)
            sc.sh(v, "%s send" % sc.TOOL)  # the first, full transfer; later ones are incremental
            fresh_failed = failed_units(v)
            luks = sc.sh(v, "cryptsetup luksUUID %s" % PART).stdout.strip()

            # (1a) only the service masked: udev leaves it alone, but the timer, which runs all the time, comes due
            # while the mask is on and fails, and stays failed after the unmask: no daily send until the next boot
            sc.sh(v, "mkdir -p $(dirname %s) && printf '[Timer]\\nOnActiveSec=20s\\n' > %s && systemctl daemon-reload && "
                     "systemctl restart atom-restore-send.timer" % (TIMER_NOW, TIMER_NOW))
            before = invocation(v)
            sc.sh(v, "systemctl mask --runtime %s" % UNIT)
            sc.sh(v, "udevadm trigger --action=add --settle %s && sleep 25" % PART)
            self.assertEqual(invocation(v), before, "send started although masked")
            self.assertEqual(sc.sh(v, "systemctl show -P Result atom-restore-send.timer").stdout.strip(), "resources")
            self.assertIn("atom-restore-send.timer", failed_units(v))
            sc.sh(v, "systemctl unmask --runtime %s && systemctl reset-failed atom-restore-send.timer" % UNIT)

            # (1b) the recipe of 9.2: both masked and the timer stopped; then unmasked and the timer started again
            sc.sh(v, "systemctl restart atom-restore-send.timer")
            sc.sh(v, HANDS_OFF)
            sc.sh(v, "udevadm trigger --action=add --settle %s && sleep 25" % PART)
            self.assertEqual(invocation(v), before, "send started although masked")
            self.assertFalse(sc.sh(v, "test -e /dev/mapper/atom-restore-target", check=False).returncode == 0)
            self.assertEqual(failed_units(v), fresh_failed)
            self.assertEqual(sc.sh(v, "systemctl show -P ActiveState atom-restore-send.timer").stdout.strip(), "inactive")
            sc.sh(v, HANDS_ON)
            self.assertEqual(sc.sh(v, "systemctl show -P ActiveState atom-restore-send.timer").stdout.strip(), "active")
            sc.sh(v, "rm %s && systemctl daemon-reload && systemctl restart atom-restore-send.timer && sleep 25" % TIMER_NOW)
            self.assertEqual(failed_units(v), fresh_failed)

            # (2) not masked: resizing the partition of the attached (closed) disk
            before = invocation(v)
            watch_udev(v)
            sc.sh(v, "parted -s %s resizepart 1 100%%" % "/dev/vdb")
            events = udev_events(v)
            started = invocation(v) != before
            facts["resizepart"] = {"events": events, "send_started": started}
            if started:
                wait_inactive(v)
                facts["resizepart"]["send_result"] = sc.sh(v, "systemctl show -P Result %s" % UNIT).stdout.strip()
            print("\nT-hands-off, resizepart: %s" % json.dumps(facts["resizepart"], indent=1), file=sys.stderr)
            # found 2026-11-22: only `change` events (vdb and vdb1), so the rule (`ACTION=="add"`, E.8) starts nothing
            self.assertTrue(events, "no udev event for the resize")
            self.assertEqual({action for action, _, _ in events}, {"change"})
            self.assertFalse(started, "send started on the resize")

            # (3) opened by hand under another name, mounted, then send
            sc.sh(v, "cryptsetup open --key-file /etc/atom-restore/keys/%s.key %s backup-hand && mkdir -p /mnt/hand && "
                     "mount /dev/mapper/backup-hand /mnt/hand" % (luks, PART))
            listing = sc.sh(v, "find /mnt/hand -maxdepth 2 | sort").stdout
            res = sc.sh(v, "%s send" % sc.TOOL, check=False)
            said = res.stdout + res.stderr  # the refusal is an error message, on stderr
            facts["open_by_hand"] = (res.returncode, said.strip().splitlines()[-3:])
            self.assertEqual(res.returncode, 1, said)
            # /mnt is a link to /var/mnt on Bazzite; lsblk names the real directory
            self.assertIn("is open by hand as /dev/mapper/backup-hand and mounted at /var/mnt/hand", said)
            self.assertIn("umount /var/mnt/hand; cryptsetup close backup-hand", said)
            self.assertFalse(sc.sh(v, "test -e /dev/mapper/atom-restore-target", check=False).returncode == 0)
            self.assertEqual(sc.sh(v, "find /mnt/hand -maxdepth 2 | sort").stdout, listing)
            sc.sh(v, "umount /mnt/hand && cryptsetup close backup-hand")
            print("\nT-hands-off facts: %s" % json.dumps(facts, indent=1), file=sys.stderr)
