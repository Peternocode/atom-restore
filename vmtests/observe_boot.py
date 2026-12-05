"""The experiment of M15 step 1 (spec 10.7, ADR-0102): what greenboot and GRUB do when a new deployment fails a
required check, on a fresh install without /sysroot/ostree/bootc. An observation, not a test: `python3 vmtests/observe_boot.py`, about 15 minutes; read the output."""
# ruff: noqa: E501  (shell commands for the guest, kept as they were run)
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import vm  # noqa: E402
LOOK = ("cat /proc/sys/kernel/random/boot_id; grep -oE 'm15=1' /proc/cmdline || echo no-karg; ls /etc/m15-broken 2>/dev/null || echo no-marker; "
        "grub2-editenv - list | tr '\\n' ' '; echo; ostree admin status | grep -v origin | tr '\\n' ' '")
def show(v, c):
    r = v.ssh(c, check=False, timeout=600)
    print("$ %s\n%s%s" % (c, r.stdout, r.stderr[-600:]), flush=True)
def check(v, test):
    show(v, "mkdir -p /etc/greenboot/check/required.d && printf '#!/bin/sh\\n%s\\n' > /etc/greenboot/check/required.d/50_m15.sh && chmod 755 /etc/greenboot/check/required.d/50_m15.sh" % test)
def follow(v, label, quiet_for=150, limit=700):
    start, last, changed = time.time(), None, time.time()
    v.ssh("systemctl reboot", check=False, timeout=60)
    time.sleep(15)
    while time.time() - start < limit:
        r = v.ssh(LOOK, check=False, timeout=20)
        if not r.returncode and r.stdout.split("\n")[0] != last:
            last, changed = r.stdout.split("\n")[0], time.time()
            print("%s, seen at %ds: %s" % (label, changed - start, " | ".join(r.stdout.split("\n")[1:])), flush=True)
        elif last and time.time() - changed > quiet_for:
            break
        time.sleep(3)
    show(v, LOOK)
    show(v, "journalctl --no-pager -o cat -u greenboot-healthcheck | grep -E 'greenboot|oot counter|ollback|next-deployment' | grep -vE 'Skipping|watchdog' | tail -12")

print("=== A: staged deployment (greenboot arms itself)", flush=True)
with vm.VM(name="m15") as v:
    check(v, "! grep -q m15=1 /proc/cmdline")
    show(v, "rpm-ostree kargs --append=m15=1 2>&1 | tail -3; ostree admin status | grep -v origin")
    follow(v, "A")
    show(v, "grub2-editenv - list; journalctl --no-pager -o cat -u greenboot-set-rollback-trigger -u greenboot-rollback 2>/dev/null | tail -8; ls /boot/greenboot* /var/lib/greenboot /etc/greenboot 2>&1")

print("=== B: deployed at once, one more reboot after the counter is spent", flush=True)
with vm.VM(name="m15") as v:
    check(v, "test ! -e /etc/m15-broken")
    show(v, "csum=$(ostree admin status | awk '$1==\"*\"{print $3}' | sed 's/\\.[0-9]*$//'); ostree admin deploy --os=default --karg-proc-cmdline $csum >/dev/null 2>&1; "
            "d=/sysroot/ostree/deploy/default/deploy/$csum.2; unshare -m sh -c \"mount -o remount,rw /sysroot && touch $d/etc/m15-broken\"; ls $d/etc/m15-broken")
    follow(v, "B")
    follow(v, "B, extra reboot")
