"""M15, rule 1 of ADR-0106: can a person take the pinned copy in the boot menu on screen. What GRUB shows at a boot of
a fresh install with a pinned copy, then with keys pressed. An observation, not a test: `python3 vmtests/observe_menu.py`,
about 5 minutes; the screens are in the VM's log directory."""
# ruff: noqa: E501  (shell commands for the guest, kept as they were run)
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import vm  # noqa: E402

PIN = ("set -e; read os csum serial <<<$(rpm-ostree status --json | python3 -c 'import json,sys; d=[d for d in json.load(sys.stdin)[\"deployments\"] if d[\"booted\"]][0]; print(d[\"osname\"], d[\"checksum\"], d[\"serial\"])'); "
       "ostree admin deploy --os=$os --origin-file=/sysroot/ostree/deploy/$os/deploy/$csum.$serial.origin --karg-proc-cmdline --retain --not-as-default $csum; ostree admin pin 1")


def show(v, c):
    r = v.ssh(c, check=False, timeout=600)
    print("$ %s\n%s%s" % (c, r.stdout, r.stderr[-600:]), flush=True)


def watch(v, label, key=None, seconds=25):
    """Reboot and take a screen every second; `key` is pressed several times a second all the while."""
    v.ssh("systemctl reboot", check=False, timeout=60)
    start, n = time.time(), 0
    while time.time() - start < seconds:
        if key:
            for _ in range(4):
                v.keys(key)
                time.sleep(0.15)
        else:
            time.sleep(0.7)
        path = v.screenshot()
        os.replace(path, os.path.join(os.path.dirname(path), "%s-%02d.png" % (label, n)))
        n += 1
    print("%s: %d screens in %s" % (label, n, v.log_dir()), flush=True)


with vm.VM(name="menu") as v:
    show(v, "grep PRETTY /etc/os-release; grub2-editenv - list; grep -nE 'timeout|menu_auto_hide|menu_show|boot_success|hidden|fastboot' /boot/grub2/grub.cfg; ls /boot/grub2; cat /etc/default/grub")
    show(v, PIN)
    show(v, "ostree admin status; ls /boot/loader/entries; grep -h ^title /boot/loader/entries/*")
    before = v.boot_id()
    watch(v, "plain")
    v.wait_boot(before)
    # as a person: the Up arrow all the while the machine starts (the menu stays, the first entry stays chosen),
    # then down to the entry of the copy, (ostree:1) here, and Enter
    before = v.boot_id()
    watch(v, "up", key="up")
    v.keys("down")
    time.sleep(1)
    os.replace(v.screenshot(), os.path.join(v.log_dir(), "chosen.png"))
    v.keys("ret")
    v.wait_boot(before)
    show(v, "rpm-ostree status --json | python3 -c 'import json,sys; print([(d[\"booted\"], d[\"pinned\"]) for d in json.load(sys.stdin)[\"deployments\"]])'")
