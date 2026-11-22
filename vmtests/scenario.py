"""Steps of the restore scenarios of spec E.20, shared by the VM tests: a source VM that is set up, populated and
backed up to a shared backup disk, and a target VM, a fresh overlay that the disk is restored onto."""
import hashlib
import json
import os
import shlex
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import vm  # noqa: E402,F401  (the tests import vm after this module put tools/ on the path)

HERE = os.path.dirname(os.path.abspath(__file__))
DIST = "/var/tmp/smartsnap-dist"
TOOL = DIST + "/smartsnap"
POOL = "/var/mnt/btr_pool"
HOME = "/var/home/tester"
PASSPHRASE = "vm-backup-disk-passphrase"  # a test VM only
MOUNT = "/run/media/backup"               # where the target opens the disk by hand (7.1)
MAPPER = "smartsnap-backup"


def sh(v, command, check=True, timeout=1800):
    return v.ssh(command, check=check, timeout=timeout)


def prepare_source(v):
    """The tool as on the development machine: the pool mounted and in fstab (appendix A, finding 1 fixed), then
    `install` from the built file with btrbk beside it (E.11), the user given as sudo would give it."""
    v.install_build(DIST)
    sh(v, "mkdir -p {p} && mount -o subvolid=5 $(findmnt -n -o SOURCE --nofsroot /sysroot) {p} && "
          "echo \"UUID=$(findmnt -n -o UUID --nofsroot /sysroot) {p} btrfs subvolid=5,compress=zstd:1,nofail 0 0\" "
          ">> /etc/fstab".format(p=POOL))
    sh(v, "SUDO_USER=tester %s install --yes" % TOOL)


def populate(v):
    v.put(os.path.join(HERE, "populate.sh"), DIST + "/populate.sh")
    sh(v, "TOOL=%s bash %s/populate.sh" % (TOOL, DIST))


def enroll(v, device="/dev/vdb"):
    """`disk enroll` of the second virtual disk: the passphrase from a private file, the confirmation phrase read from
    the refusal and typed back, as tools/loop-test.sh does."""
    sh(v, "umask 077 && printf %%s %s > /root/backup-pass" % shlex.quote(PASSPHRASE))
    refused = sh(v, "%s disk enroll %s --passphrase-file /root/backup-pass --name vm-disk </dev/null" % (TOOL, device),
                 check=False)
    phrase = next(line.split("type exactly: ", 1)[1] for line in refused.stdout.splitlines() if "type exactly: " in line)
    sh(v, "printf '%%s\\n' %s | %s disk enroll %s --passphrase-file /root/backup-pass --name vm-disk"
       % (shlex.quote(phrase), TOOL, device))


def manifest(v, root):
    sh(v, "mkdir -p %s" % DIST)
    v.put(os.path.join(HERE, "manifest.py"), DIST + "/manifest.py")
    return json.loads(sh(v, "python3 -I %s/manifest.py %s" % (DIST, shlex.quote(root))).stdout)


def prepare_target(v):
    """What the fresh system has before the restore besides the base image (E.20): the NM profile of the same name,
    as if the same network had been connected during the installation, without the DNS server and with its own psk;
    the system account of T-ids with another number."""
    sh(v, "nmcli connection add type wifi con-name smartsnap-test ifname '*' ssid SmartsnapTestNet "
          "connection.autoconnect no wifi-sec.key-mgmt wpa-psk wifi-sec.psk target-secret-psk >/dev/null")
    # T-ids: the system account of populate.sh, created here under another number (700 there)
    sh(v, "useradd --system --uid 701 --user-group --no-create-home smartsnap-ids")


def open_disk(v):
    """What the person does on the fresh system (7.1): open the disk with the passphrase and mount it."""
    sh(v, "printf %%s %s | cryptsetup open --key-file=- /dev/vdb %s && mkdir -p %s && mount /dev/mapper/%s %s"
       % (shlex.quote(PASSPHRASE), MAPPER, MOUNT, MAPPER, MOUNT))


# A terminal for a command, with the answers piped in: `script` is not in the image, Python's pty is.
PTY = ("import os, pty, sys; status = pty.spawn(sys.argv[1:]); "
       "sys.exit(os.waitstatus_to_exitcode(status))")


def on_terminal(v, command, answers, check=False):
    """`command` (a list) on a terminal, the answers typed in order, because without one every question is answered
    no (section 8). The output ends with `exit=<code>`."""
    feed = "".join(a + "\n" for a in answers)
    return sh(v, "printf %s | python3 -I -c %s %s; echo \"exit=$?\""
              % (shlex.quote(feed), shlex.quote(PTY), " ".join(shlex.quote(c) for c in command)), check=check)


def restore(v, answers, check=False, extra=()):
    """`<disk>/smartsnap/smartsnap restore system`, answering the questions in order (`y`/`n`) on a terminal."""
    command = ["%s/smartsnap/smartsnap" % MOUNT, "restore", "system", "--backup-root", MOUNT] + list(extra)
    return on_terminal(v, command, answers, check=check)


def compare(expected, got, skip=()):
    """Differences between two manifests as lines; paths under any prefix of `skip` are not compared."""
    lines = []
    for path in sorted(set(expected) | set(got)):
        if any(path == s or path.startswith(s + "/") for s in skip):
            continue
        if path not in got:
            lines.append("missing: %s" % path)
        elif path not in expected:
            lines.append("extra: %s" % path)
        elif expected[path] != got[path]:
            lines.append("differs: %s: %s != %s" % (path, expected[path], got[path]))
    return lines


# --- the cache of the prepared source (E.20) ----------------------------------------------------------------------------
# The source VM is needed only for what it leaves behind: the backup disk after `send` and the manifest of its data.
# Both are kept under a key of everything that goes into them; a restore test restores from an overlay on the cached
# disk, so nothing a target writes reaches it.

CACHE_PREFIX = "cache-"


def cache_key():
    """A hash of what the prepared source depends on: the build, btrbk, the scripts of this directory and the base image
    (its size and time: hashing 14 GB would cost more than it saves)."""
    h = hashlib.sha256()
    tool = os.path.join(HERE, "..", "build", "smartsnap")
    for path in (tool, vm.HOST_BTRBK, os.path.join(HERE, "populate.sh"), os.path.join(HERE, "manifest.py"),
                 os.path.join(HERE, "scenario.py")):
        with open(path, "rb") as fh:
            h.update(hashlib.sha256(fh.read()).digest())
    base = os.stat(os.path.join(vm.vm_dir(), vm.BASE))
    h.update(("%d %d" % (base.st_size, base.st_mtime_ns)).encode())
    return h.hexdigest()[:16]


def cached_source():
    """(name of the cached backup disk, manifest of the source's `home`): built by a source VM on a cache miss
    (about 10 minutes), taken from the cache otherwise. Older cache entries are removed on a miss."""
    key = cache_key()
    disk, listing = "%s%s" % (CACHE_PREFIX, key), os.path.join(vm.vm_dir(), "%s%s.json" % (CACHE_PREFIX, key))
    if not (os.path.exists(os.path.join(vm.vm_dir(), disk + ".qcow2")) and os.path.exists(listing)):
        for name in os.listdir(vm.vm_dir()):
            if name.startswith(CACHE_PREFIX):
                os.remove(os.path.join(vm.vm_dir(), name))
        building = "cache-building"
        vm.VM(name="cache-src", backup=building).discard_backup()
        with vm.VM(name="cache-src", backup=building) as src:
            prepare_source(src)
            populate(src)
            enroll(src)
            expected = manifest(src, HOME)
            sh(src, "%s send" % TOOL)
        os.rename(os.path.join(vm.vm_dir(), building + ".qcow2"), os.path.join(vm.vm_dir(), disk + ".qcow2"))
        os.chmod(os.path.join(vm.vm_dir(), disk + ".qcow2"), 0o444)
        with open(listing + ".part", "w") as fh:  # last, so that a cache entry with a manifest is complete
            json.dump(expected, fh)
        os.rename(listing + ".part", listing)
    with open(listing) as fh:
        return disk, json.load(fh)


class Timer:
    """Where the minutes of a VM test go: `lap(name)` prints the time since the previous lap, a summary follows
    on `done()`. Printed to stderr, so it shows with `-v` and in the log of a run."""

    def __init__(self):
        self.start = self.last = time.monotonic()
        self.laps = []

    def lap(self, name):
        now = time.monotonic()
        self.laps.append((name, now - self.last))
        self.last = now
        print("  [%6.1f s] %s" % (self.laps[-1][1], name), file=sys.stderr, flush=True)

    def done(self):
        print("  timing, %.0f s in all:" % (time.monotonic() - self.start), file=sys.stderr)
        for name, seconds in sorted(self.laps, key=lambda lap: -lap[1]):
            print("    %6.1f s  %s" % (seconds, name), file=sys.stderr)
