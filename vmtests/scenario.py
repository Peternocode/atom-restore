"""Steps of the restore scenarios of spec E.20, shared by the VM tests: a source VM that is set up, populated and
backed up to a shared backup disk, and a target VM, a fresh overlay that the disk is restored onto."""
import functools
import gzip
import hashlib
import inspect
import json
import os
import re
import shlex
import sys
import time
from typing import NamedTuple

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import vm  # noqa: E402,F401  (the tests import vm after this module put tools/ on the path)
import build as program  # noqa: E402  (tools/build.py)
import tdiff  # noqa: E402  (beside this module)

HERE = os.path.dirname(os.path.abspath(__file__))
DIST = vm.GUEST_DIST
TOOL = DIST + "/atom-restore"
POOL = "/var/mnt/btr_pool"
HOME = "/var/home/tester"
PASSPHRASE = "vm-backup-disk-passphrase"  # a test VM only
BUILD = os.path.join(HERE, "..", "build", "atom-restore")


@functools.lru_cache(maxsize=None)  # once a run
def build_under_test():
    """The program the run tests, built from the sources when the run first needs it (E.20), not when this module is
    imported (the unit tests import it): never what an earlier build left.
    Its sha256 is printed: it says which bytes were tested (the build is reproducible)."""
    program.build(BUILD)
    with open(BUILD, "rb") as fh:
        digest = hashlib.sha256(fh.read()).hexdigest()
    print("program under test: sha256 %s" % digest, file=sys.stderr)
    return digest

MOUNT = "/run/media/backup"               # where the target opens the disk by hand (7.1)
MAPPER = "atom-restore-backup"


def sh(v, command, check=True, timeout=1800):
    return v.ssh(command, check=check, timeout=timeout)


def way_back(out):
    """What a person follows of the lines of return in a terminal's output: the commands without `sudo`, in the order
    printed, and the number of the boot menu's entry (None when none is said)."""
    lines = out.replace("\r", "").splitlines()
    found = [line.split(": sudo ", 1)[1].strip() for line in lines if ": sudo " in line]
    entry = re.search(r"ends in \(ostree:(\d+)\)", out)
    return ([c for c in found if c.startswith(("mv -T --exchange ", "ostree admin set-default "))],
            int(entry.group(1)) if entry else None)


def prepare_source(v):
    """The tool as on the development machine: the pool mounted and in fstab (appendix A, finding 1 fixed), then
    `install` from the built file with btrbk beside it (E.11), the user given as sudo would give it."""
    build_under_test()
    v.install_build(DIST)
    sh(v, "mkdir -p {p} && mount -o subvolid=5 $(findmnt -n -o SOURCE --nofsroot /sysroot) {p} && "
          "echo \"UUID=$(findmnt -n -o UUID --nofsroot /sysroot) {p} btrfs subvolid=5,compress=zstd:1,nofail 0 0\" "
          ">> /etc/fstab".format(p=POOL))
    sh(v, "SUDO_USER=tester %s install --yes" % TOOL)


FLATPAK_REPO = DIST + "/flatpak-repo"  # under /var/tmp: not a directory that B7 offers (7.5)


def local_flatpak(v):
    """The Flatpak repository on the machine and its remote `vmtest-test` (local-flatpak.sh): the source installs
    from it, and T-full's target needs the remote for C2, as a real system has Flathub."""
    sh(v, "mkdir -p %s" % DIST)
    v.put(os.path.join(HERE, "local-flatpak.sh"), DIST + "/local-flatpak.sh")
    sh(v, "REPO=%s bash %s/local-flatpak.sh --system" % (FLATPAK_REPO, DIST))


def populate(v):
    """The data set (populate.sh), with what it needs from outside brought in without the network (E.15)."""
    v.put(os.path.join(HERE, "populate.sh"), DIST + "/populate.sh")
    v.put(os.path.join(HERE, "local-flatpak.sh"), DIST + "/local-flatpak.sh")
    v.put(vm.asset(vm.BUSYBOX_ARCHIVE), DIST + "/busybox.tar")
    sh(v, "chmod 0644 %s/busybox.tar && TOOL=%s FLATPAK_REPO=%s LOCAL_FLATPAK=%s/local-flatpak.sh BUSYBOX=%s/busybox.tar "
          "bash %s/populate.sh" % (DIST, TOOL, FLATPAK_REPO, DIST, DIST, DIST))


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


# The recipe the person runs (E.22, ADR-0088), as the disk carries it: the golden file equals `home_manifest.RECIPE`
# byte for byte (test_disk_format), so T-diff runs the bytes the program puts on the disk without importing it.
RECIPE = os.path.join(HERE, "..", "tests", "fixtures", "disk-format-2", "atom-restore", "manifest.sh")
RECIPE_GUEST = "/run/vmtest-tdiff/manifest.sh"  # under /run: in no tree the recipe lists


def recipe(v, root):
    """The manifest of `root` by the recipe, as text (T-diff, E.20)."""
    sh(v, "mkdir -p %s" % os.path.dirname(RECIPE_GUEST))
    v.put(RECIPE, RECIPE_GUEST)
    return sh(v, "sh %s %s" % (RECIPE_GUEST, shlex.quote(root))).stdout


def tdiff_trees(v, home, var, etc="/etc"):
    """The manifests of the three trees of T-diff: `home` and `var` as subvolumes (a snapshot, or the live mount
    point), `/etc`."""
    return {"home": recipe(v, home), "var": recipe(v, var), "etc": recipe(v, etc)}


POOL_VIEW = "/run/vmtest-tdiff/pool"


def pool_trees(v):
    """The manifests of T-diff of the target (F, R) as the source's are made, from the subvolumes, not from the live
    mount points: the top level of the system's btrfs mounted privately, so that `home` and `var` are seen without the
    file systems mounted on them (the pool, `rpc_pipefs`), as a snapshot is (one file system each, 7.8, E.11)."""
    sh(v, 'mkdir -p %s && mount -o subvolid=5 "$(findmnt -nvo SOURCE /sysroot)" %s' % (POOL_VIEW, POOL_VIEW))
    try:
        return tdiff_trees(v, POOL_VIEW + "/home", POOL_VIEW + "/var")
    finally:
        sh(v, "umount %s" % POOL_VIEW)


FACTS = {  # what T-diff compares besides the trees (10.5 step 5)
    "kargs": "cat /proc/cmdline",
    "passwd": "getent passwd",
    "group": "getent group",
    "image": "rpm-ostree status --booted --json | python3 -c 'import json,sys; "
             "print(json.load(sys.stdin)[\"deployments\"][0].get(\"container-image-reference\"))'",
}


def facts(v):
    return {name: sh(v, command).stdout for name, command in FACTS.items()}


def prepare_target(v, adapter=True):
    """What the fresh system has before the restore besides the base image (E.20): the NM profile of the same name,
    as if the same network had been connected during the installation, without the DNS server and with its own psk;
    the system account of T-ids with another number; the Bluetooth adapter of the source (the directory its address
    names, which is how `capture` lists adapters), as the same hardware would have it, unless `adapter` is False."""
    # a fresh boot runs a transaction of its own for a while, and the image's updater stages new deployments; the
    # restore (A5) needs rpm-ostree idle and the booted deployment the only one
    sh(v, "systemctl disable --now uupd.timer bootc-fetch-apply-updates.timer 2>/dev/null; "
          "for i in $(seq 120); do rpm-ostree status 2>/dev/null | grep -q 'State: idle' && break; sleep 1; done")
    sh(v, "nmcli connection add type wifi con-name vmtest-test ifname '*' ssid VmTestNet "
          "connection.autoconnect no wifi-sec.key-mgmt wpa-psk wifi-sec.psk target-secret-psk >/dev/null")
    # T-ids: the system account of populate.sh, created here under another number (700 there)
    sh(v, "useradd --system --uid 701 --user-group --no-create-home vmtest-ids")
    if adapter:
        sh(v, "install -d -m 0755 /var/lib/bluetooth/AA:BB:CC:DD:EE:FF")


def open_disk(v):
    """What the person does on the fresh system (7.1): open the disk with the passphrase and mount it."""
    sh(v, "printf %%s %s | cryptsetup open --key-file=- /dev/vdb %s && mkdir -p %s && mount /dev/mapper/%s %s"
       % (shlex.quote(PASSPHRASE), MAPPER, MOUNT, MAPPER, MOUNT))


def take_tool(v):
    """What a test that runs `restore system` by hand takes first: the passphrase in a file and the tool from the disk,
    which is left closed."""
    sh(v, "umask 077 && printf %%s %s > /root/backup-pass" % shlex.quote(PASSPHRASE))
    open_disk(v)
    sh(v, "install -m 0755 %s/atom-restore/atom-restore /root/atom-restore && umount %s && cryptsetup close %s"
       % (MOUNT, MOUNT, MAPPER))


# A terminal for a command, answered by the text of its questions (ADR-0114): `script` is not in the image, Python's
# pty is. argv: the pairs [[text, answer], ...] as JSON, then the command. A question is a prompt that ends the output
# so far and is quiet for a moment; it takes the next pair when the text of the pair is in what was printed since the
# last answer. A question the next pair does not match ends the run with the marker `UNEXPECTED QUESTION`, a pair
# never used is named by `UNUSED ANSWERS`; both end the output before `exit=`.
PTY = r"""
import json, os, pty, re, select, sys
pairs, command = json.loads(sys.argv[1]), sys.argv[2:]
pid, fd = pty.fork()
if pid == 0:
    os.execvp(command[0], command)
asking = re.compile(r"[?:.\]] $")
seen, start, used, code = "", 0, 0, None
while True:
    ready = select.select([fd], [], [], 0.3)[0]
    if ready:
        try:
            data = os.read(fd, 65536)
        except OSError:
            break
        if not data:
            break
        os.write(1, data)
        seen += data.decode("utf-8", "replace")
    elif asking.search(seen) and len(seen) > start:
        since = seen[start:]
        if used < len(pairs) and pairs[used][0] in since:
            os.write(fd, (pairs[used][1] + "\n").encode())
            used += 1
            start = len(seen)
        else:
            print("\nUNEXPECTED QUESTION (next answer: %r): %s" % (pairs[used] if used < len(pairs) else None, since[-400:]))
            os.kill(pid, 15)
            code = 99
            break
_, status = os.waitpid(pid, 0)
if used < len(pairs):
    print("\nUNUSED ANSWERS: %s" % pairs[used:])
    code = code or 98
sys.exit(code or os.waitstatus_to_exitcode(status))
"""


# The texts that identify the questions of `restore system` (what is printed since the last answer, ADR-0114)
Q_SCENARIO = "restore or copy?"  # what this restore is (ADR-0132); `--identity backup|new` answers it in advance
Q_GATE = "Apply?"  # the one go-ahead of the restore; the pool, the copy and the phases ask nothing after it
A_ANSWERS = [(Q_GATE, "y"), (Q_SCENARIO, "r")]  # phase A, up to the reboot (`--no-reboot` holds it); the gate is first
A_ANSWERS_COPY = [(Q_GATE, "y"), (Q_SCENARIO, "c")]  # the same for a computer that is not the backed-up one
B_ANSWERS = []  # nothing: the template of /etc is printed, not asked (ADR-0132)


def on_terminal(v, command, answers, check=False):
    """`command` (a list) on a terminal, `answers` the pairs (text of the question, answer) in the order the questions
    come, because without a terminal every question is answered no (section 8). The output ends with `exit=<code>`.
    A question without its pair, or a pair without its question, fails the test here, naming the text."""
    result = sh(v, "python3 -I -c %s %s %s; echo \"exit=$?\""
                % (shlex.quote(PTY), shlex.quote(json.dumps([list(a) for a in answers])),
                   " ".join(shlex.quote(c) for c in command)), check=check)
    for marker in ("UNEXPECTED QUESTION", "UNUSED ANSWERS"):
        if marker in result.stdout:
            raise AssertionError(result.stdout[result.stdout.index(marker) - 1:])
    return result


def restore(v, answers, check=False, extra=()):
    """`<disk>/atom-restore/atom-restore restore system`, answering its questions by their text (ADR-0114)."""
    command = ["%s/atom-restore/atom-restore" % MOUNT, "restore", "system", "--backup-root", MOUNT] + list(extra)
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
VARIANTS = ("full", "small")  # small: without the image's system Flatpaks (ADR-0090)


def stale_entries(names, variant):
    """The files of the cache that a miss of `variant` removes: its own older entries and those of the format before
    the variants (`cache-<key>`), never the other variant's, which then would be built again on every run."""
    others = tuple("%s%s-" % (CACHE_PREFIX, v) for v in VARIANTS if v != variant)
    return sorted(n for n in names if n.startswith(CACHE_PREFIX) and not n.startswith(others))


def cache_key():
    """A hash of what the prepared source depends on: the build, btrbk, the data scripts, the fetched busybox, the code
    of the functions that build the source (not the target's: a change there must not cost a rebuild) and the base
    image (its size and time: hashing 14 GB would cost more than it saves)."""
    build_under_test()
    h = hashlib.sha256()
    for path in (BUILD, vm.HOST_BTRBK, os.path.join(HERE, "populate.sh"), os.path.join(HERE, "manifest.py"),
                 os.path.join(HERE, "local-flatpak.sh"), vm.asset(vm.BUSYBOX_ARCHIVE), RECIPE):
        with open(path, "rb") as fh:
            h.update(hashlib.sha256(fh.read()).digest())
    # not local_flatpak: the target's
    for function in (sh, prepare_source, populate, enroll, manifest, recipe, tdiff_trees, facts, cached_source):
        h.update(inspect.getsource(function).encode())
    h.update(repr((DIST, TOOL, POOL, HOME, PASSPHRASE, FLATPAK_REPO, RECIPE_GUEST, FACTS)).encode())
    base = os.stat(os.path.join(vm.vm_dir(), vm.BASE))
    h.update(("%d %d" % (base.st_size, base.st_mtime_ns)).encode())
    return h.hexdigest()[:16]


class Source(NamedTuple):
    """What the prepared source leaves: the cached backup disk (a name for `vm.backup_overlay`), the manifest of the
    newest backup, and the savepoint made before the last change, with the manifest of that moment and its date;
    for T-diff, the manifests of the recipe of what the last `send` sent (`tdiff`: {tree: text}), the `config-diff`
    of its capture and the facts of the source."""
    disk: str
    final: dict
    savepoint: dict
    savepoint_date: str
    tdiff: dict
    etc_diff: str
    facts: dict
    flatpaks: list


def missing(source, home=(), var=(), flatpaks=()):
    """What a scenario needs of its source and the source lacks (ADR-0090): paths of the newest backup's `home` and
    `var` (relative to the subvolume) and system Flatpaks; a check of a restore cannot pass for want of anything to
    restore. Empty when all are there."""
    var_tree = tdiff.parse(source.tdiff["var"]) if var else {}
    return (["home: " + p for p in home if p not in source.final] + ["var: " + p for p in var if p not in var_tree]
            + ["flatpak: " + a for a in flatpaks if a not in source.flatpaks])


def cached_source(variant="full"):
    """The prepared source: built by a source VM on a cache miss (about 5 minutes), taken from the cache otherwise.
    Older cache entries of the variant are removed on a miss (`stale_entries`). `small` uninstalls the image's system
    Flatpaks but `org.example.Hello` and its runtime before the savepoint (ADR-0090). The order is the data, a
    savepoint, a pause so that the next `send` has another minute in its names, one more file, then the `send` (so
    `--date` has two moments to choose from)."""
    assert variant in VARIANTS, variant
    name = "%s%s-%s" % (CACHE_PREFIX, variant, cache_key())
    disk, listing = name, os.path.join(vm.vm_dir(), name + ".json")
    if not (os.path.exists(os.path.join(vm.vm_dir(), disk + ".qcow2")) and os.path.exists(listing)):
        for stale in stale_entries(os.listdir(vm.vm_dir()), variant):
            os.remove(os.path.join(vm.vm_dir(), stale))
        building = "cache-building"
        vm.VM(name="cache-src", backup=building).discard_backup()
        with vm.VM(name="cache-src", backup=building) as src:
            prepare_source(src)
            populate(src)
            if variant == "small":
                sh(src, "flatpak list --system --app --columns=application | grep -vx org.example.Hello "
                        "| xargs -r flatpak uninstall --system -y --noninteractive >/dev/null && "
                        "flatpak uninstall --system -y --noninteractive --unused >/dev/null")
            flatpaks = sh(src, "flatpak list --system --app --columns=application").stdout.split()
            enroll(src)
            sh(src, "%s savepoint create vmtest-test" % TOOL)
            at_savepoint = manifest(src, HOME)
            stamp = sh(src, "ls %s/_btrbk_snap | sed -n 's/^home-savepoint\\.//p'" % POOL).stdout.strip()
            time.sleep(70)
            sh(src, "runuser -u tester -- sh -c \"echo later > %s/Documents/after-savepoint.txt\"" % HOME)
            final = manifest(src, HOME)
            sh(src, "%s send" % TOOL)
            newest = {sv: sh(src, "ls %s/_btrbk_snap | grep -E '^%s\\.[0-9]' | sort | tail -n 1" % (POOL, sv)).stdout.strip()
                      for sv in ("home", "var")}
            trees = tdiff_trees(src, "%s/_btrbk_snap/%s" % (POOL, newest["home"]), "%s/_btrbk_snap/%s" % (POOL, newest["var"]))
            etc_diff = sh(src, "cat /var/home/.atom-restore/capture/etc-diff.txt").stdout
            source_facts = facts(src)
        with gzip.open(listing + ".tdiff.gz", "wt", encoding="utf-8") as fh:  # some hundred MB of text, a tenth packed
            json.dump(trees, fh)
        os.rename(os.path.join(vm.vm_dir(), building + ".qcow2"), os.path.join(vm.vm_dir(), disk + ".qcow2"))
        vm.record_written(disk + ".qcow2", "cache of the prepared source")
        os.chmod(os.path.join(vm.vm_dir(), disk + ".qcow2"), 0o444)
        date = "%s-%s-%sT%s:%s" % (stamp[0:4], stamp[4:6], stamp[6:8], stamp[9:11], stamp[11:13])
        with open(listing + ".part", "w") as fh:  # last, so that a cache entry with a manifest is complete
            json.dump({"final": final, "savepoint": at_savepoint, "savepoint_date": date, "etc_diff": etc_diff,
                       "facts": source_facts, "flatpaks": flatpaks}, fh)
        os.rename(listing + ".part", listing)
    with open(listing) as fh:
        data = json.load(fh)
    with gzip.open(listing + ".tdiff.gz", "rt", encoding="utf-8") as fh:
        trees = json.load(fh)
    return Source(disk, data["final"], data["savepoint"], data["savepoint_date"], trees, data["etc_diff"], data["facts"],
                  data["flatpaks"])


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
