"""The observation of installations (M13 step 2, spec 10.5, E.20, ADR-0043): what a reboot changes by itself (the
noise), what makes an installation unique, and what another image changes. Each comparison changes one thing:

    noise       one installation, boot 1 against boot 2
    unique      `base` against `base2`: the same ISO, another installation on other hardware, minus the noise
    image       `base2` against `base3`: the same hardware, another ISO, minus what is unique and the noise

Run by hand, one base at a time (the base of a VM is `$SMARTSNAP_VM_BASE`, E.19):

    SMARTSNAP_VM_BASE=base  python3 vmtests/observe.py snap --reboot
    SMARTSNAP_VM_BASE=base2 python3 vmtests/observe.py snap
    SMARTSNAP_VM_BASE=base3 python3 vmtests/observe.py snap
    python3 vmtests/observe.py analyze

A snapshot is the manifest of `/etc` and of `/var` (without the subvolumes below it, `home` among them) with the
SELinux labels, and a few facts; it is written to `<vm dir>/observe/<base>-boot<n>.json`. Nothing is written to the
guest outside `/run` before the manifests are taken.
"""
import argparse
import json
import os
import re
import shlex
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import vm  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
GUEST = "/run/smartsnap-observe"
TREES = {"etc": "/etc", "var": "/var"}
FACTS = {
    "machine-id": "cat /etc/machine-id",
    "hostname": "hostnamectl --static; hostnamectl --transient",
    "links": "ip -br link",
    "kargs": "cat /proc/cmdline",
    "image": "rpm-ostree status --json --booted | python3 -c 'import json,sys; d=json.load(sys.stdin)"
             "[\"deployments\"][0]; print(d.get(\"container-image-reference\"), d.get(\"version\"))'",
    "dmi": "cat /sys/class/dmi/id/sys_vendor /sys/class/dmi/id/product_name /sys/class/dmi/id/product_uuid",
    "disks": "lsblk -dno NAME,SERIAL",
    "failed": "systemctl --failed --no-legend",
}
CONTENT = ("type", "size", "sha256", "target")
LABEL = "security.selinux"
# Parts of a path that are new at every boot or installation: an id of 32 hex digits (a boot, a machine) and the
# random suffix of a private directory of systemd (`…-chronyd.service-dzKy5D`).
VOLATILE = ((re.compile(r"[0-9a-f]{32}"), "<id>"), (re.compile(r"(\.service|\.scope)-[A-Za-z0-9]{6}\b"), r"\1-<rnd>"))


def shape(path):
    for pattern, repl in VOLATILE:
        path = pattern.sub(repl, path)
    return path


def observe_dir():
    d = os.path.join(vm.vm_dir(), "observe")
    os.makedirs(d, exist_ok=True)
    return d


def settle(v, quiet=30, limit=900):
    """Wait until the system has no jobs for `quiet` seconds (E.19: the first boot has settled)."""
    v.ssh("systemctl is-system-running --wait", check=False, timeout=limit)
    deadline, since = time.monotonic() + limit, None
    while time.monotonic() < deadline:
        jobs = v.ssh("systemctl list-jobs --no-legend", check=False, timeout=60).stdout.strip()
        if jobs:
            since = None
        elif since is None:
            since = time.monotonic()
        elif time.monotonic() - since >= quiet:
            return
        time.sleep(5)


def take(v):
    v.ssh("mkdir -p %s" % GUEST)
    v.put(os.path.join(HERE, "manifest.py"), GUEST + "/manifest.py")
    snap = {"base": vm.BASE[:-len(".qcow2")], "hardware": vm.hardware()}
    for tree, root in TREES.items():
        out = v.ssh("python3 -I %s/manifest.py --labels --xdev %s" % (GUEST, shlex.quote(root)), timeout=3600).stdout
        snap[tree] = json.loads(out)
    snap["facts"] = {k: v.ssh(c, check=False, timeout=120).stdout for k, c in FACTS.items()}
    return snap


def snap(reboot):
    base = vm.BASE[:-len(".qcow2")]
    with vm.VM(name="observe", port=2240, vnc=4) as v:
        for boot in (1, 2) if reboot else (1,):
            if boot == 2:
                v.reboot()
            settle(v)
            path = os.path.join(observe_dir(), "%s-boot%d.json" % (base, boot))
            with open(path, "w") as f:
                json.dump(take(v), f, indent=1, sort_keys=True)
            print("written: %s" % path)


def attributes(a, b):
    """What differs between two entries of a manifest: content, mode, owner, label, xattrs."""
    out = []
    if any(a.get(k) != b.get(k) for k in CONTENT):
        out.append("content")
    if a.get("mode") != b.get("mode"):
        out.append("mode")
    if (a.get("owner"), a.get("group")) != (b.get("owner"), b.get("group")):
        out.append("owner")
    xa, xb = dict(a.get("xattrs", {})), dict(b.get("xattrs", {}))
    if xa.pop(LABEL, None) != xb.pop(LABEL, None):
        out.append("label")
    if xa != xb:
        out.append("xattrs")
    return out


def compare(a, b):
    """{(tree, path): what differs} between two snapshots: `only in A`, `only in B`, or the attributes."""
    out = {}
    for tree in TREES:
        ta, tb = a[tree], b[tree]
        for path in sorted(set(ta) | set(tb)):
            if path not in tb:
                out[(tree, path)] = ["only in A"]
            elif path not in ta:
                out[(tree, path)] = ["only in B"]
            else:
                diff = attributes(ta[path], tb[path])
                if diff:
                    out[(tree, path)] = diff
    return out


def minus(diff, *others):
    """The entries of `diff` that none of `others` explains: a path of the same shape (`shape`) with the same kind of
    difference."""
    explained = {}
    for other in others:
        for (tree, path), kinds in other.items():
            explained.setdefault((tree, shape(path)), set()).update(kinds)
    return {(t, p): v for (t, p), v in diff.items() if not set(v) <= explained.get((t, shape(p)), set())}


def load(name):
    with open(os.path.join(observe_dir(), name + ".json")) as f:
        return json.load(f)


def report(title, diff):
    lines = ["## %s: %d" % (title, len(diff))]
    lines += ["%s %s: %s" % (tree, path, ", ".join(kinds)) for (tree, path), kinds in sorted(diff.items())]
    return "\n".join(lines) + "\n"


def analyze():
    base1, base2, base3 = load("base-boot1"), load("base2-boot1"), load("base3-boot1")
    noise = compare(base1, load("base-boot2"))
    unique = minus(compare(base1, base2), noise)
    image = minus(compare(base2, base3), unique, noise)
    text = report("noise (base, boot 1 against boot 2)", noise) + "\n" + report(
        "unique (base against base2, minus the noise)", unique) + "\n" + report(
        "image (base2 against base3, minus what is unique and the noise)", image)
    path = os.path.join(observe_dir(), "analysis.txt")
    with open(path, "w") as f:
        f.write(text)
    print(text)
    print("written: %s" % path)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("snap")
    sp.add_argument("--reboot", action="store_true", help="a second snapshot after a reboot (the noise)")
    sub.add_parser("analyze")
    a = p.parse_args(argv)
    if a.cmd == "snap":
        snap(a.reboot)
    else:
        analyze()
    return 0


if __name__ == "__main__":
    sys.exit(main())
