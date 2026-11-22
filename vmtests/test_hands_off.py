"""T-hands-off (spec 9.2): work on the backup disk by hand while smartsnap is installed and its disk enrolled.

The backup disk has a partition here (on the development machine the LUKS container is a partition too), so that
`parted resizepart` has something to resize. One VM, three cases, in order:
(1) `systemctl mask --runtime smartsnap-send.service`, then the disk "plugged in" (a udev add event) and the timer
    firing: no `send` runs, no unit fails;
(2) not masked, `parted resizepart` on the attached disk: the udev events that arrive, and whether `send` starts;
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
UNIT = "smartsnap-send.service"
EVENTS = "/run/hands-off-udev.txt"
TIMER_NOW = "/run/systemd/system/smartsnap-send.timer.d/hands-off.conf"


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
            sc.sh(v, "parted -s /dev/vdb mklabel gpt mkpart backup 1MiB 60%")
            sc.sh(v, "udevadm settle")
            sc.enroll(v, PART)
            sc.sh(v, "%s send" % sc.TOOL)  # the first, full transfer; later ones are incremental
            fresh_failed = failed_units(v)
            luks = sc.sh(v, "cryptsetup luksUUID %s" % PART).stdout.strip()

            # (1) masked: plugged in and the timer firing
            before = invocation(v)
            sc.sh(v, "systemctl mask --runtime %s" % UNIT)
            sc.sh(v, "udevadm trigger --action=add --settle %s" % PART)
            sc.sh(v, "mkdir -p $(dirname %s) && printf '[Timer]\\nOnActiveSec=2s\\n' > %s && systemctl daemon-reload && "
                     "systemctl restart smartsnap-send.timer && sleep 8" % (TIMER_NOW, TIMER_NOW))
            facts["masked"] = {"timer": sc.sh(v, "systemctl show -P ActiveState,Result smartsnap-send.timer").stdout.split(),
                               "failed": failed_units(v)}
            self.assertEqual(invocation(v), before, "send started although masked")
            self.assertFalse(sc.sh(v, "test -e /dev/mapper/smartsnap-target", check=False).returncode == 0)
            self.assertEqual(failed_units(v), fresh_failed)
            sc.sh(v, "rm %s && systemctl daemon-reload && systemctl restart smartsnap-send.timer" % TIMER_NOW)
            sc.sh(v, "systemctl unmask --runtime %s" % UNIT)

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
            self.assertTrue(events, "no udev event for the resize")

            # (3) opened by hand under another name, mounted, then send
            sc.sh(v, "cryptsetup open --key-file /etc/smartsnap/keys/%s.key %s backup-hand && mkdir -p /mnt/hand && "
                     "mount /dev/mapper/backup-hand /mnt/hand" % (luks, PART))
            listing = sc.sh(v, "find /mnt/hand -maxdepth 2 | sort").stdout
            res = sc.sh(v, "%s send" % sc.TOOL, check=False)
            facts["open_by_hand"] = (res.returncode, res.stdout.strip().splitlines()[-1:])
            self.assertEqual(res.returncode, 1, res.stdout)
            self.assertIn("is open by hand as /dev/mapper/backup-hand and mounted at /mnt/hand", res.stdout)
            self.assertIn("umount /mnt/hand; cryptsetup close backup-hand", res.stdout)
            self.assertFalse(sc.sh(v, "test -e /dev/mapper/smartsnap-target", check=False).returncode == 0)
            self.assertEqual(sc.sh(v, "find /mnt/hand -maxdepth 2 | sort").stdout, listing)
            sc.sh(v, "umount /mnt/hand && cryptsetup close backup-hand")
            print("\nT-hands-off facts: %s" % json.dumps(facts, indent=1), file=sys.stderr)
