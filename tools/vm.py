#!/usr/bin/env python3
"""VM harness for the tests of level 2 (spec 9.1, note E.19). Standard library only, no root.

QEMU runs in a rootless podman container (tools/vm/Containerfile); the host needs podman, ssh and
/dev/kvm. Disk images live in the VM directory ($VMTEST_DIR, default ~/VMs/smartsnap), which is
an excluded no-CoW subvolume (5.7).

    python3 tools/vm.py build                 # the QEMU container image
    python3 tools/vm.py fetch                 # what the tests take from outside, once (E.19): the only step but
                                              # `build` that uses the network; the VMs have none (E.15)
    python3 tools/vm.py install --iso PATH    # once: the real installer, by hand over VNC -> base.qcow2
                                              # (VMTEST_BASE=NAME: another system -> NAME.qcow2, E.19)
    python3 tools/vm.py seal                  # once, after the first boot: base.qcow2 becomes read-only
    python3 tools/vm.py noop                  # boot an overlay, run a command over ssh, power off, discard
    python3 tools/vm.py boot [--name N]       # boot an overlay and leave it running
    python3 tools/vm.py ssh  [--name N] -- CMD
    python3 tools/vm.py stop [--name N] [--keep]
    python3 tools/vm.py screenshot [--name N]
    python3 tools/vm.py click [--name N] X Y [--double] [--shot S]   # input over QMP: the installer can be
    python3 tools/vm.py type  [--name N] TEXT [--shot S]              # driven without a VNC client (E.19)
    python3 tools/vm.py keys  [--name N] QCODE... [--shot S]
    python3 tools/vm.py writes [SINCE]        # what the VM disks took on the host, per day (E.20)

What the disk images of a run took on the host is appended to <vm dir>/writes.log when they are removed (and when a
cache of the prepared source is made): the space the image had allocated, a lower bound of what was written, since
a block written twice counts once.

Logs of every run go to <vm dir>/logs/<name>-<time>/: the guest journal forwarded live over vsock from
the first moment of the initrd (journal.log), and before power-off what ssh can collect (E.19).

The guest is never changed to make it testable: the LUKS passphrase, the ssh listener and root's
authorized key reach it as systemd credentials in SMBIOS type 11, read anew at every boot (E.19).
"""
import argparse
import base64
import json
import os
import shutil
import signal
import socket
import struct
import subprocess
import sys
import threading
import time

IMAGE = "localhost/smartsnap-vm"
CONTAINERFILE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vm")
FIRMWARE_CODE = "/usr/share/edk2/ovmf/OVMF_CODE_4M.qcow2"
FIRMWARE_VARS = "/usr/share/edk2/ovmf/OVMF_VARS_4M.qcow2"

# What the person types into the installer (E.19). A test VM only: these are not secrets.
GUEST_USER = "tester"
GUEST_PASSWORD = "tester"
LUKS_PASSPHRASE = "smartsnap-vm"

def base_names(name=None):
    """The disk and the UEFI variables of a base image: `base` is the Bazzite of the VM tests; another name, from
    $VMTEST_BASE, is another system installed the same way (M9: `kinoite`), for recording it (E.19)."""
    name = name or os.environ.get("VMTEST_BASE") or "base"
    if not name.replace("-", "").isalnum():
        raise HarnessError("VMTEST_BASE must be a plain name: %r" % name)
    return name + ".qcow2", name + "-vars.qcow2"


class HarnessError(Exception):
    pass


BASE, BASE_VARS = base_names()

# The machine a base image was installed on and its overlays boot on (E.19): the system disk's serial, the network
# card and the SMBIOS type 1 fields. A base installed with other values keeps them in `<name>-hardware.json`, so that
# every boot of it sees the machine it was installed on (M13 step 2: two installations on different hardware).
DEFAULT_HARDWARE = {"disk_serial": "atom-restore-system", "nic_model": "virtio-net-pci", "mac": None, "smbios": {}}


def hardware_file(base=None):
    return (base or BASE)[:-len(".qcow2")] + "-hardware.json"


def hardware(base=None):
    """The hardware of `base` (default: the base of this run): the defaults, updated from its `-hardware.json`."""
    hw = dict(DEFAULT_HARDWARE, smbios={})
    try:
        with open(_path(hardware_file(base))) as f:
            hw.update(json.load(f))
    except FileNotFoundError:
        pass
    return hw
SYSTEM_DISK_GIB = 64
BACKUP_DISK_GIB = 48
BOX_DISK_GIB = 1  # the black box: a stick, not a backup disk (ADR-0126)
MEMORY_MIB = 4096
INSTALL_MEMORY_MIB = 8192  # the live system keeps its changes in RAM; with 4 GiB the installer stalled
CPUS = 4
BOOT_TIMEOUT = 600
GUEST_DIST = "/var/tmp/vmtest-dist"  # where the build and the scripts of a test go in the guest (E.19)
HOST_BTRBK = "/var/usrlocal/bin/btrbk"

# What the tests take from outside, fetched once by `fetch` into the VM directory (E.19): the busybox image of the
# containers of the data set (E.20), pinned by the digest of its amd64 manifest and saved under the name the data
# script uses. A new version is a change of this line.
BUSYBOX = "docker.io/library/busybox@sha256:a46257e06c82ad85242d0d38077d0a52d9896389ca60a1a59d3463db586e5fa4"
BUSYBOX_NAME = "docker.io/library/busybox:latest"
BUSYBOX_ARCHIVE = "busybox.tar"


def vm_dir():
    return os.environ.get("VMTEST_DIR") or os.path.expanduser("~/VMs/smartsnap")


def _run(argv, check=True, capture=False, timeout=None):
    result = subprocess.run(argv, check=False, timeout=timeout, text=True,
                            stdout=subprocess.PIPE if capture else None,
                            stderr=subprocess.PIPE if capture else None)
    if check and result.returncode != 0:
        detail = (result.stderr or "").strip() if capture else ""
        raise HarnessError("%s exited with %d%s" % (argv[0], result.returncode, (": " + detail) if detail else ""))
    return result


def container(argv, name=None, detach=False, iso_dir=None):
    """Run argv inside the QEMU image with the VM directory at /vm (and the ISO's directory at /iso)."""
    cmd = ["podman", "run", "--rm", "--userns=keep-id", "--security-opt", "label=disable",
           "--device", "/dev/kvm", "--device", "/dev/vhost-vsock", "--network", "host", "-v", "%s:/vm" % vm_dir(), "-w", "/vm"]
    if iso_dir:
        cmd += ["-v", "%s:/iso:ro" % iso_dir]
    if name:
        cmd += ["--name", name]
    if detach:
        cmd.append("-d")
    return _run(cmd + [IMAGE] + list(argv), capture=detach)


def build():
    _run(["podman", "build", "-t", IMAGE, CONTAINERFILE_DIR])


def fetch():
    """The assets of the tests into the VM directory; one that is there already is kept (E.19)."""
    path = _path(BUSYBOX_ARCHIVE)
    if os.path.exists(path):
        print("fetch: %s is there" % path)
        return
    _run(["skopeo", "copy", "-q", "--override-os", "linux", "--override-arch", "amd64", "docker://" + BUSYBOX,
          "docker-archive:%s.part:%s" % (path, BUSYBOX_NAME)])
    os.rename(path + ".part", path)
    print("fetch: %s" % path)


def asset(name):
    """The path of a fetched asset; a missing one is a stop with what to run, never a download (E.15)."""
    path = _path(name)
    if not os.path.exists(path):
        raise HarnessError("no %s in %s; run python3 tools/vm.py fetch" % (name, vm_dir()))
    return path


def _path(name):
    return os.path.join(vm_dir(), name)


def _check_vm_dir():
    d = vm_dir()
    if not os.path.isdir(d):
        raise HarnessError("%s does not exist. Create it inside an excluded no-CoW subvolume (E.19)" % d)


def qemu_argv(disk, vars_file, vnc, extra=(), memory=MEMORY_MIB, disk_serial=DEFAULT_HARDWARE["disk_serial"]):
    return ["qemu-system-x86_64", "-machine", "q35,accel=kvm", "-cpu", "host", "-smp", str(CPUS),
            "-m", str(memory),
            "-drive", "if=pflash,format=qcow2,unit=0,readonly=on,file=" + FIRMWARE_CODE,
            "-drive", "if=pflash,format=qcow2,unit=1,file=/vm/" + vars_file,
            "-drive", "if=none,id=system,format=qcow2,discard=unmap,file=/vm/" + disk,
            "-device", "virtio-blk-pci,drive=system,serial=%s,bootindex=0" % disk_serial,
            "-vga", "virtio", "-device", "qemu-xhci", "-device", "usb-tablet",
            "-display", "none", "-vnc", "127.0.0.1:%d" % vnc] + list(extra)


def install(iso, vnc=1, hw=None):
    """Boot the installer with an empty system disk. The person installs by hand over VNC (E.19); the
    harness reaches the live system and later the installed one as VM `install` (ssh, screenshot, logs).
    `hw`: other hardware than the defaults, kept beside the base for its later boots."""
    _check_vm_dir()
    if os.path.exists(_path(BASE)) and not os.access(_path(BASE), os.W_OK):
        raise HarnessError("%s is sealed; remove it by hand to install again" % _path(BASE))
    iso = os.path.abspath(iso)
    if not os.path.isfile(iso):
        raise HarnessError("no such ISO: %s" % iso)
    container(["qemu-img", "create", "-q", "-f", "qcow2", "/vm/" + BASE, "%dG" % SYSTEM_DISK_GIB])
    container(["cp", FIRMWARE_VARS, "/vm/" + BASE_VARS])
    if hw:
        with open(_path(hardware_file()), "w") as f:
            json.dump(dict(DEFAULT_HARDWARE, **hw), f, indent=2, sort_keys=True)
    print("Installer on VNC 127.0.0.1:%d (krdc vnc://127.0.0.1:%d). In the installer:" % (vnc, 5900 + vnc))
    print("  whole disk, encryption on, passphrase %r; user %r, password %r" % (LUKS_PASSPHRASE, GUEST_USER, GUEST_PASSWORD))
    print("When it is done, let it reboot from the disk, log in once, wait for the first-boot setup,")
    print("then shut down from the desktop. QEMU exits with the VM. Then: python3 tools/vm.py seal")
    vm = VM(name="install")
    smbios = vm.smbios_args()
    print("Logs: %s; ssh: python3 tools/vm.py ssh --name install -- CMD" % vm.prepare_run())
    extra = ["-drive", "if=none,id=cd,media=cdrom,readonly=on,file=/iso/" + os.path.basename(iso),
             "-device", "ide-cd,drive=cd,bus=ide.0,bootindex=1"] + vm.channel_args() + smbios
    try:
        container(qemu_argv(BASE, BASE_VARS, vnc, extra, memory=INSTALL_MEMORY_MIB,
                            disk_serial=hardware()["disk_serial"]), name=vm.container,
                  iso_dir=os.path.dirname(iso))
    finally:
        vm._stop_listener()
        vm.discard()


def seal():
    for name in (BASE, BASE_VARS):
        os.chmod(_path(name), 0o444)
    print("sealed: %s" % ", ".join(_path(n) for n in (BASE, BASE_VARS)))


def _credential(name, value):
    encoded = base64.b64encode(value.encode()).decode()
    return ["-smbios", "type=11,value=io.systemd.credential.binary:%s=%s" % (name, encoded)]


JOURNAL_PORT_BASE = 20000
_QCODES = {" ": "spc", "-": "minus", "_": "shift-minus", ".": "dot", ",": "comma", "/": "slash", "=": "equal",
           ":": "shift-semicolon", ";": "semicolon", "@": "shift-2", "\n": "ret"}
COLLECTED = [
    ("journalctl.txt", "journalctl -b --no-pager -o short-precise"),
    ("failed-units.txt", "systemctl --failed --no-pager"),
    ("systemd-analyze.txt", "systemd-analyze; systemd-analyze critical-chain --no-pager; systemd-analyze blame --no-pager"),
    ("dmesg.txt", "dmesg"),
]


def read_export(stream):
    """Entries of the journal export format from a binary stream: `KEY=value` lines, or a key alone followed
    by a 64-bit little-endian length, the value and a newline; an empty line ends an entry."""
    entry = {}
    while True:
        line = stream.readline()
        if not line:
            return
        if line == b"\n":
            if entry:
                yield entry
            entry = {}
            continue
        line = line.rstrip(b"\n")
        if b"=" in line:
            key, value = line.split(b"=", 1)
        else:
            raw = stream.read(8)
            if len(raw) < 8:
                return
            key, value = line, stream.read(struct.unpack("<Q", raw)[0])
            stream.read(1)
        entry[key.decode("ascii", "replace")] = value.decode("utf-8", "replace")


def format_entry(entry):
    usec = int(entry.get("__REALTIME_TIMESTAMP", "0") or 0)
    stamp = time.strftime("%H:%M:%S", time.localtime(usec / 1e6)) + ".%06d" % (usec % 1000000)
    ident = entry.get("SYSLOG_IDENTIFIER") or entry.get("_COMM") or "?"
    pid = entry.get("_PID")
    return "%s %s%s: %s\n" % (stamp, ident, "[%s]" % pid if pid else "", entry.get("MESSAGE", ""))


def journal_listen(port, out, pidfile=None):
    """Receive the journal that the guest's journald forwards (credential journal.forward_to_socket). The
    initrd and the booted system connect one after the other; each connection is read by its own thread."""
    server = socket.socket(socket.AF_VSOCK, socket.SOCK_STREAM)
    server.bind((socket.VMADDR_CID_ANY, port))
    server.listen()
    if pidfile:
        with open(pidfile, "w") as f:
            f.write("%d\n" % os.getpid())
    lock = threading.Lock()
    with open(out, "a") as f:
        def receive(conn):
            with conn:
                for entry in read_export(conn.makefile("rb")):
                    with lock:
                        f.write(format_entry(entry))
                        f.flush()
        while True:
            conn, _ = server.accept()
            threading.Thread(target=receive, args=(conn,), daemon=True).start()


class VM:
    """An overlay on the sealed base image, with an empty backup disk, reached over ssh as root."""

    def __init__(self, name="t", port=2222, vnc=2, backup=None, smbios=None, box=None):
        """`backup` names a backup disk shared between VMs (`<backup>.qcow2`, kept by `discard`, removed by
        `discard_backup`); without it the VM has its own, removed with the overlay. `smbios`: SMBIOS type 1
        fields (manufacturer, product, serial, uuid) for another machine (E.20). `box` names a third, small disk
        `<box>.qcow2` for the black box (ADR-0126): empty, outliving this VM like a real stick outlives a system
        disk, removed by `discard_box`."""
        self.name, self.port, self.vnc, self.smbios, self.box = name, port, vnc, smbios or {}, box
        self.container = "smartsnap-vm-" + name
        self.owns_backup = backup is None
        self.files = [name + ".qcow2", name + "-vars.qcow2", (backup or name + "-backup") + ".qcow2", name + ".serial",
                      name + ".qmp", name + ".logdir", name + ".listener"]
        self.vsock_port = JOURNAL_PORT_BASE + port  # the guest CID is the ssh port: unique per running VM

    def __enter__(self):
        try:
            self.start()
        except BaseException:
            self.stop()
            self.discard()
            raise
        return self

    def __exit__(self, *exc):
        self.stop()
        self.discard()

    def log_dir(self):
        """The directory of the current run, recorded so that a later `stop` finds it."""
        try:
            with open(_path(self.files[5])) as f:
                return f.read().strip()
        except FileNotFoundError:
            return None

    def _new_log_dir(self):
        d = os.path.join(vm_dir(), "logs", "%s-%s" % (self.name, time.strftime("%Y%m%dT%H%M%S")))
        os.makedirs(d)
        with open(_path(self.files[5]), "w") as f:
            f.write(d + "\n")
        return d

    def _start_listener(self, log_dir):
        """Detached with `setsid -f`, so that it outlives a `boot` command and nothing here waits for it;
        it writes its own pid file, which `_stop_listener` reads."""
        with open(os.path.join(log_dir, "listener.err"), "w") as err:
            subprocess.run(["setsid", "-f", sys.executable, os.path.abspath(__file__), "journal-listen",
                            "--port", str(self.vsock_port), "--out", os.path.join(log_dir, "journal.log"),
                            "--pidfile", _path(self.files[6])],
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err, check=True)

    def _stop_listener(self):
        try:
            with open(_path(self.files[6])) as f:
                pid = int(f.read())
        except (FileNotFoundError, ValueError):
            return
        time.sleep(1)  # the last lines of the shutdown
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        if os.path.exists(_path(self.files[6])):
            os.remove(_path(self.files[6]))

    def key(self):
        key = _path("id_ed25519")
        if not os.path.exists(key):
            _run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "smartsnap-vm", "-f", key])
        return key

    def running(self):
        return _run(["podman", "container", "exists", self.container], check=False).returncode == 0

    def start(self, timeout=BOOT_TIMEOUT):
        _check_vm_dir()
        if not os.path.exists(_path(BASE)):
            raise HarnessError("no base image; run `install` and `seal` first")
        if self.running():
            raise HarnessError("%s is already running" % self.container)
        disk, vars_file, backup = self.files[:3]
        if not os.path.exists(_path(disk)):
            container(["qemu-img", "create", "-q", "-f", "qcow2", "-b", BASE, "-F", "qcow2", "/vm/" + disk])
            shutil.copyfile(_path(BASE_VARS), _path(vars_file))
            os.chmod(_path(vars_file), 0o644)
        if not os.path.exists(_path(backup)):
            container(["qemu-img", "create", "-q", "-f", "qcow2", "/vm/" + backup, "%dG" % BACKUP_DISK_GIB])
        extra = ["-drive", "if=none,id=backup,format=qcow2,discard=unmap,file=/vm/" + backup,
                 "-device", "virtio-blk-pci,drive=backup,serial=atom-restore-backup"] + self.channel_args()
        extra += self.smbios_args()
        if self.box:
            if not os.path.exists(_path(self.box + ".qcow2")):
                container(["qemu-img", "create", "-q", "-f", "qcow2", "/vm/%s.qcow2" % self.box, "%dG" % BOX_DISK_GIB])
            extra += ["-drive", "if=none,id=box,format=qcow2,file=/vm/%s.qcow2" % self.box,
                      "-device", "virtio-blk-pci,drive=box,serial=atom-restore-box"]
        self.prepare_run()
        container(qemu_argv(disk, vars_file, self.vnc, extra, disk_serial=hardware()["disk_serial"]),
                  name=self.container, detach=True)
        self.wait_ssh(timeout)

    def smbios_args(self):
        """SMBIOS type 1 of the base's hardware, with the fields this VM was given over them."""
        fields = dict(hardware()["smbios"], **self.smbios)
        return ["-smbios", "type=1," + ",".join("%s=%s" % kv for kv in sorted(fields.items()))] if fields else []

    def prepare_run(self):
        """A new log directory and the journal receiver for it; returns the directory."""
        log_dir = self._new_log_dir()
        self._start_listener(log_dir)
        return log_dir

    def channel_args(self):
        """Everything the harness talks to the guest through: network with the ssh port and nothing beyond the
        host (`restrict=on`, E.15), QMP, vsock for the journal, and the credentials (E.19)."""
        with open(self.key() + ".pub") as f:
            pubkey = f.read()
        hw = hardware()
        nic = "user,model=%s,restrict=on,hostfwd=tcp:127.0.0.1:%d-:22" % (hw["nic_model"], self.port)
        if hw["mac"]:
            nic += ",mac=" + hw["mac"]
        return (["-nic", nic,
                 "-serial", "file:/vm/" + self.files[3], "-qmp", "unix:/vm/%s,server=on,wait=off" % self.files[4],
                 "-device", "vhost-vsock-pci,guest-cid=%d" % self.port]
                + _credential("journal.forward_to_socket", "vsock:2:%d" % self.vsock_port)
                + _credential("cryptsetup.passphrase", LUKS_PASSPHRASE)
                + _credential("ssh.listen", "0.0.0.0:22")
                + _credential("ssh.authorized_keys.root", pubkey))

    def ssh_argv(self, command):
        return ["ssh", "-i", self.key(), "-p", str(self.port), "-o", "BatchMode=yes", "-o", "ConnectTimeout=5",
                "-o", "StrictHostKeyChecking=no", "-o", "UserKnownHostsFile=/dev/null", "-o", "LogLevel=ERROR",
                "root@127.0.0.1", command]

    def ssh(self, command, check=True, capture=True, timeout=None):
        return _run(self.ssh_argv(command), check=check, capture=capture, timeout=timeout)

    def wait_ssh(self, timeout):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if not self.running():
                raise HarnessError("QEMU exited during boot; see %s" % self.log_dir())
            if self.ssh("true", check=False, timeout=30).returncode == 0:
                return
            time.sleep(5)
        self.screenshot()
        raise HarnessError("no ssh after %d s; journal and screen are in %s" % (timeout, self.log_dir()))

    def qmp(self, command, **arguments):
        """One QMP command. The socket is reached through /proc/self/fd, because the absolute path of
        the VM directory can exceed the 108 bytes of a unix socket address."""
        fd = os.open(vm_dir(), os.O_RDONLY | os.O_DIRECTORY)
        try:
            with socket.socket(socket.AF_UNIX) as s:
                s.connect("/proc/self/fd/%d/%s" % (fd, self.files[4]))
                f = s.makefile("rw")
                f.readline()  # greeting
                reply = None
                for msg in ({"execute": "qmp_capabilities"}, {"execute": command, "arguments": arguments}):
                    f.write(json.dumps(msg) + "\n")
                    f.flush()
                    reply = json.loads(f.readline())
                    while "event" in reply:
                        reply = json.loads(f.readline())
                    if "error" in reply:
                        raise HarnessError("QMP %s: %s" % (msg["execute"], reply["error"].get("desc")))
                return reply.get("return")
        finally:
            os.close(fd)

    def screenshot(self):
        """The screen into the run's log directory, which is inside the VM directory (/vm in the container)."""
        log_dir = self.log_dir() or _path("logs")
        os.makedirs(log_dir, exist_ok=True)
        name = "screen-%s.png" % time.strftime("%H%M%S")
        self.qmp("screendump", filename="/vm/" + os.path.relpath(os.path.join(log_dir, name), vm_dir()), format="png")
        return os.path.join(log_dir, name)

    def click(self, x, y, button="left", double=False, size=(1280, 800)):
        """A click at screen pixel (x, y): the usb-tablet takes absolute coordinates 0..32767."""
        move = [{"type": "abs", "data": {"axis": "x", "value": x * 32767 // (size[0] - 1)}},
                {"type": "abs", "data": {"axis": "y", "value": y * 32767 // (size[1] - 1)}}]
        self.qmp("input-send-event", events=move)
        for _ in range(2 if double else 1):
            for down in (True, False):
                self.qmp("input-send-event", events=[{"type": "btn", "data": {"down": down, "button": button}}])
                time.sleep(0.05)

    def keys(self, *combos):
        """Key combinations as QEMU qcodes, for example keys("ret"), keys("ctrl-a", "tab")."""
        for combo in combos:
            self.qmp("send-key", keys=[{"type": "qcode", "data": k} for k in combo.split("-")])
            time.sleep(0.05)

    def type_text(self, text):
        for ch in text:
            self.keys(_QCODES.get(ch) or ("shift-" + ch.lower() if ch.isupper() else ch))

    def collect_logs(self):
        """What the guest can tell about this boot, saved before power-off; a failing command is recorded too."""
        log_dir = self.log_dir()
        if not log_dir:
            return
        for name, command in COLLECTED:
            r = self.ssh(command, check=False, timeout=120)
            with open(os.path.join(log_dir, name), "w") as f:
                f.write(r.stdout)
                if r.returncode:
                    f.write("\n# exit %d: %s\n" % (r.returncode, r.stderr.strip()))

    def stop(self, timeout=120):
        if not self.running():
            self._stop_listener()
            return
        if self.ssh("true", check=False, timeout=30).returncode == 0:
            self.collect_logs()
        self.ssh("systemctl poweroff", check=False, timeout=30)
        deadline = time.monotonic() + timeout
        while self.running() and time.monotonic() < deadline:
            time.sleep(2)
        if self.running():
            _run(["podman", "rm", "-f", self.container], check=False, capture=True)
        self._stop_listener()

    def discard(self):
        for i, name in enumerate(self.files):
            if i == 2 and not self.owns_backup:
                continue
            if os.path.exists(_path(name)):
                if name.endswith(".qcow2"):
                    record_written(name, "overlay of %s" % self.name)
                os.remove(_path(name))

    def discard_box(self):
        if self.box and os.path.exists(_path(self.box + ".qcow2")):
            record_written(self.box + ".qcow2", "black box disk of %s" % self.name)
            os.remove(_path(self.box + ".qcow2"))

    def discard_backup(self):
        if os.path.exists(_path(self.files[2])):
            record_written(self.files[2], "backup disk of %s" % self.name)
            os.remove(_path(self.files[2]))

    def put(self, local, remote):
        """Copy a file of the host into the running VM (as root)."""
        argv = self.ssh_argv("")[:-2]  # without the destination and the command
        argv = ["scp", "-q"] + [a if a != "-p" else "-P" for a in argv[1:]] + [local, "root@127.0.0.1:" + remote]
        _run(argv, capture=True, timeout=600)

    def install_build(self, dist=GUEST_DIST):
        """The current build and btrbk next to it in the VM, as on a backup disk; `<dist>/atom-restore install`
        then places both (E.11, E.20). Returns the path of the tool in the VM."""
        tool = os.path.join(os.path.dirname(CONTAINERFILE_DIR), "..", "build", "atom-restore")
        if not os.path.exists(tool):
            raise HarnessError("no build/atom-restore; run python3 tools/build.py")
        self.ssh("mkdir -p %s" % dist)
        self.put(tool, dist + "/atom-restore")
        self.put(HOST_BTRBK, dist + "/btrbk")
        self.ssh("chmod 755 %s/atom-restore %s/btrbk" % (dist, dist))
        return dist + "/atom-restore"

    def boot_id(self):
        return self.ssh("cat /proc/sys/kernel/random/boot_id", timeout=30).stdout.strip()

    def reboot(self, timeout=BOOT_TIMEOUT):
        """Reboot the guest in the same QEMU (the credentials stay) and wait for ssh on the new boot."""
        before = self.boot_id()
        self.ssh("systemctl reboot", check=False, timeout=30)
        self.wait_boot(before, timeout)

    def reboot_to_entry(self, number, hold=40, timeout=BOOT_TIMEOUT, stuck=None):
        """Reboot and take entry `number` of the boot menu as a person does: the Up arrow all the while the machine
        goes down and starts (the menu waits one second, then stays), Down `number` times, Enter. `stuck`: the boot id
        of the last system that answered, when the guest is in one that does not (the reset button is pressed)."""
        before = stuck or self.boot_id()
        if stuck:
            self.qmp("system_reset")
        else:
            self.ssh("systemctl reboot", check=False, timeout=30)
        end = time.monotonic() + hold
        while time.monotonic() < end:
            self.keys("up")
            time.sleep(0.2)
        self.keys(*["down"] * number)
        time.sleep(1)
        self.screenshot()
        self.keys("ret")
        self.wait_boot(before, timeout)

    def wait_boot(self, before, timeout=BOOT_TIMEOUT):
        """Wait for ssh on a boot other than `before`: after a reboot the guest started itself."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            time.sleep(5)
            if self.ssh("true", check=False, timeout=30).returncode == 0 and self.boot_id() != before:
                return
        raise HarnessError("no new boot after %d s; see %s" % (timeout, self.log_dir()))


WRITES_LOG = "writes.log"


def record_written(name, why):
    """Append what the image `name` (in the VM directory) has allocated on the host to writes.log."""
    st = os.stat(_path(name))
    with open(_path(WRITES_LOG), "a") as fh:
        fh.write("%s %d %s %s\n" % (time.strftime("%Y-%m-%dT%H:%M:%S"), st.st_blocks * 512, name, why.replace(" ", "_")))


def writes(since=""):
    """What writes.log holds from `since` on (an ISO date or time, a prefix), per day and in all."""
    days, total = {}, 0
    try:
        with open(_path(WRITES_LOG)) as fh:
            for line in fh:
                when, size = line.split()[:2]
                if when >= since:
                    days[when[:10]] = days.get(when[:10], 0) + int(size)
                    total += int(size)
    except FileNotFoundError:
        pass
    for day in sorted(days):
        print("%s  %7.1f GB" % (day, days[day] / 1e9))
    print("total       %7.1f GB%s" % (total / 1e9, " since %s" % since if since else ""))


def backup_overlay(name, backing):
    """A backup disk `<name>.qcow2` that is an overlay on the read-only disk file `<backing>.qcow2` (in the VM directory):
    what a VM writes to it (`disk adopt` changes the LUKS header, the restore mounts it) stays out of `backing`.
    Pass `name` as `backup=` of a VM; `discard_backup` removes it (E.20, the cache of the prepared source)."""
    _check_vm_dir()
    if not os.path.exists(_path(backing + ".qcow2")):
        raise HarnessError("no backing disk %s.qcow2" % backing)
    if os.path.exists(_path(name + ".qcow2")):
        os.remove(_path(name + ".qcow2"))
    container(["qemu-img", "create", "-q", "-f", "qcow2", "-b", backing + ".qcow2", "-F", "qcow2", "/vm/%s.qcow2" % name])
    return name


def noop():
    """The test that closes M4: boot unattended, run a command as root over ssh, power off, discard."""
    with VM(name="noop") as vm:
        out = vm.ssh("id -u; . /etc/os-release; echo $PRETTY_NAME; lsblk -o NAME,TYPE,FSTYPE,SIZE,MOUNTPOINTS; "
                     "btrfs subvolume list /sysroot; rpm-ostree status --booted | head -5").stdout
        print(out, end="")
        if out.split("\n", 1)[0].strip() != "0":
            raise HarnessError("ssh did not log in as root")
        log_dir = vm.log_dir()
    journal = os.path.join(log_dir, "journal.log")
    if not os.path.exists(journal) or os.path.getsize(journal) == 0:
        raise HarnessError("no journal arrived over vsock: %s" % journal)
    print("noop: passed; logs in %s" % log_dir)


def main(argv=None):
    p = argparse.ArgumentParser(prog="vm.py", description=__doc__.split("\n", 1)[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build")
    sub.add_parser("fetch")
    sp = sub.add_parser("install")
    sp.add_argument("--iso", required=True)
    sp.add_argument("--disk-serial", help="another serial of the system disk (default %s)" % DEFAULT_HARDWARE["disk_serial"])
    sp.add_argument("--nic-model", help="another network card (default %s)" % DEFAULT_HARDWARE["nic_model"])
    sp.add_argument("--mac", help="the MAC address of the network card (default QEMU's)")
    sp.add_argument("--smbios", action="append", default=[], metavar="FIELD=VALUE",
                    help="an SMBIOS type 1 field: manufacturer, product, serial, uuid")
    sub.add_parser("seal")
    sub.add_parser("noop")
    sp = sub.add_parser("writes")
    sp.add_argument("since", nargs="?", default="")
    sp = sub.add_parser("journal-listen", help="internal: started by `boot`")
    sp.add_argument("--port", type=int, required=True)
    sp.add_argument("--out", required=True)
    sp.add_argument("--pidfile")
    for cmd in ("boot", "ssh", "stop", "screenshot", "click", "keys", "type"):
        sp = sub.add_parser(cmd)
        sp.add_argument("--name", default="t")
        sp.add_argument("--port", type=int, default=2222)
        if cmd == "ssh":
            sp.add_argument("command", nargs=argparse.REMAINDER)
        if cmd == "stop":
            sp.add_argument("--keep", action="store_true", help="keep the overlay for the next boot")
        if cmd == "click":
            sp.add_argument("x", type=int)
            sp.add_argument("y", type=int)
            sp.add_argument("--double", action="store_true")
            sp.add_argument("--right", action="store_true")
        if cmd in ("keys", "type"):
            sp.add_argument("text", nargs="+")
        if cmd in ("click", "keys", "type"):
            sp.add_argument("--shot", type=float, metavar="SECONDS", help="then a screenshot after SECONDS")
    a = p.parse_args(argv)
    try:
        if a.cmd == "build":
            build()
        elif a.cmd == "fetch":
            fetch()
        elif a.cmd == "install":
            hw = {k: v for k, v in (("disk_serial", a.disk_serial), ("nic_model", a.nic_model), ("mac", a.mac)) if v}
            if a.smbios:
                hw["smbios"] = dict(f.split("=", 1) for f in a.smbios)
            install(a.iso, hw=hw)
        elif a.cmd == "seal":
            seal()
        elif a.cmd == "noop":
            noop()
        elif a.cmd == "writes":
            writes(a.since)
        elif a.cmd == "journal-listen":
            journal_listen(a.port, a.out, a.pidfile)
        else:
            vm = VM(name=a.name, port=a.port)
            if a.cmd == "boot":
                vm.start()
                print("running; ssh: %s" % " ".join(vm.ssh_argv("")[:-1]))
                print("logs: %s" % vm.log_dir())
            elif a.cmd == "screenshot":
                print(vm.screenshot())
            elif a.cmd == "click":
                vm.click(a.x, a.y, button="right" if a.right else "left", double=a.double)
            elif a.cmd == "keys":
                vm.keys(*a.text)
            elif a.cmd == "type":
                vm.type_text(" ".join(a.text))
            elif a.cmd == "ssh":
                command = a.command[1:] if a.command[:1] == ["--"] else a.command
                return vm.ssh(" ".join(command), check=False, capture=False).returncode
            elif a.cmd == "stop":
                vm.stop()
                if not a.keep:
                    vm.discard()
            else:
                raise HarnessError("unknown command %s" % a.cmd)
            if a.cmd in ("click", "keys", "type") and a.shot is not None:
                time.sleep(a.shot)
                print(vm.screenshot())
    except HarnessError as e:
        print("vm: %s" % e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
