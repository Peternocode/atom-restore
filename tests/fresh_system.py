"""The fresh system for the tests of `restore system` and its phase modules (test_restore_system, test_restore_os,
test_restore_etc, test_restore_var, test_restore_after): a model of a freshly installed Bazzite on the btrfs model of
`helpers.SubvolumeRunner`, answering as the recordings `fresh-*` of the base VM image do (E.19, E.21), and the
backup disk with one backup on it. Spec E.15: one shared double, one place."""
import argparse
import json
import os
import shutil
import subprocess

from helpers import (BUNDLE_REQUIRED, POOL, SubvolumeRunner, World, call, config_json, etc_tar, fixture, lsblk_out, node,
                     write_bundle)

from smartsnap import config, differences, fstree, restore_system


RESTORE_DISK = "/run/media/backup"
RESTORE_STAMP = "20261120T1200"
RESTORE_HOME = RESTORE_DISK + "/bazzite_home/home." + RESTORE_STAMP
NVIDIA = "ostree-image-signed:docker://ghcr.io/ublue-os/bazzite-nvidia-open:stable"
# The fstab line of E.21 with the btrfs UUID of the recorded fresh system (fresh-findmnt-sysroot.txt)
POOL_LINE = "UUID=bc31db78-3db7-4263-a087-d4cf7aaa90d4 /var/mnt/btr_pool btrfs subvolid=5,compress=zstd:1,nofail 0 0"
RESTORE_DEVICE = "/dev/mapper/luks-c9cd284e-09eb-4ba3-9c31-8cf1eee785c6"
DISK_LUKS = "dc7b0513-914e-43a1-8fdc-afabbdac2189"  # the backup disk, when a test puts it on LUKS


TESTER_UID, TESTER_GID = os.getuid(), os.getgid()  # the owner of the files the test writes stands for the user `tester`
TESTER_PASSWD = "root:x:0:0:root:/root:/bin/bash\ntester:x:%d:%d::/home/tester:/bin/bash\n" % (TESTER_UID, TESTER_GID)
TESTER_GROUP = "root:x:0:\ntester:x:%d:\n" % TESTER_GID
FRESH_UUIDS = ("bc31db78-3db7-4263-a087-d4cf7aaa90d4", "de3dfc63-1570-435e-80de-6d06805c4fdd", "CF67-D79F")  # fresh-fstab


def restore_calls(runner):
    """The mutating calls without those of step A0, which every restore starts with (test_wayback checks them), and
    without the entry of the history before a restart (test_continuation)."""
    return [c for c in runner.mutating_calls() if c[:2] != ["ostree", "admin"] and c[0] != "logger"]


class PowerCut(BaseException):
    """The power goes: nothing of the program handles it."""


class Fresh(SubvolumeRunner):
    """The fresh system as recorded, on the btrfs model of `SubvolumeRunner`: `receive` and `snapshot` copy the
    tree. The pool is mounted once `mount` ran; `rpm-ostree kargs --append`, `rebase` and `install` stage a deployment
    that `kargs` and `status` then show (`layered`: the packages it requests)."""

    def __init__(self, world, pool_mounted=False, dry_run=False, exchange=True, fail=None):
        super().__init__(world, [(["findmnt", "-n", "-o", "SOURCE,UUID", "--nofsroot", "/sysroot"], 0,
                                  fixture("fresh-findmnt-sysroot.txt"), "")],
                         dry_run=dry_run, exchange=exchange, fail=fail)
        self.pool_mounted = pool_mounted
        self.disk_source = None  # the mapper of the backup disk when the test has it on LUKS (E.21, the continuation)
        self.rebooted = False
        self.cut_after = None  # an argv prefix: the power goes as the command that begins so returns, after its effect
        self.crash_at, self.crash_after = None, False  # the k-th change of the runner (from 0): the power goes before it
        # is made, or after (ADR-0120)
        self.fail_at = None  # the k-th call of the runner, a read or a change (from 0), returns an error once
        self.spawned = self.changes = 0
        self.kargs = fixture("fresh-kargs.txt").strip()
        self.staged = None  # the reference of a staged deployment
        self.busy = []  # the changes the system is making: the lock is held and the status names the first while there is one
        self.lock_only = False  # a tool that is not rpm-ostree holds the lock (bootc): no transaction in the status
        self.refusals = 0  # how many changes of rpm-ostree are refused as if one had begun in between
        self.copies = []  # the deployments `ostree admin deploy` added (step A0), each a dict of the status
        self.booted_reference = None  # another image than the recorded one booted (ADR-0038: not a flagship)
        self.layered = []  # the requested packages of the staged deployment
        self.registry = {}  # reference: the digest a rebase to it stages (none given: the status shows no digest)
        self.staged_digest = None  # set by a rebase; otherwise the staged deployment keeps the booted image
        # faults, for the checks after each step (7.2): snapshots that come out read-only, a receive whose
        # result carries no received UUID
        self.readonly_snapshots = set()
        self.receive_without_uuid = False
        self.selinux = True  # False: `selinuxenabled` exits 1, as on a system without SELinux
        self.short_copies = set()  # destinations of `cp -a` that come out one file short, the first one
        self.semanage = fixture("fresh-semanage-export.txt")  # the local changes of SELinux here (`semanage export`)
        self.fresh_diff = fixture("fresh-config-diff.txt")
        self.restorecon = []
        self.flatpaks = ["org.mozilla.firefox"]  # system Flatpaks of the fresh system
        self.flatpak_fails = set()
        self.flatpak_error = "error: Unable to connect"  # what a failing `flatpak install` says
        self.owners = {}  # path: (uid, gid) where it is not the test's own: what `find` reports and `chown -h` sets
        self.unlabeled = ""  # what `restorecon -n -v` would still relabel
        self.relabel_fixes = True  # a `restorecon -R` relabels it; False: the policy cannot (the step must fail)
        for n, i in (("root", 256), ("home", 257), ("var", 258)):
            self.add(POOL + "/" + n, i)
        world.put(POOL + "/home/tester/old-file", "the fresh system's\n")

    def _copy_owners(self, src, dst):
        """The owners the test set below `src` (`self.owners`) hold below `dst` too, as a copy keeps them."""
        for p, o in list(self.owners.items()):
            if p == src or p.startswith(src + "/"):
                self.owners[dst + p[len(src):]] = o

    def _spawn(self, argv, *, input, text, timeout):
        n, self.spawned = self.spawned, self.spawned + 1
        if self.fail_at == n:
            self.fail_at = None
            return 1, "", "injected failure of the call %d: %s" % (n, " ".join(argv))
        change = None
        if self.calls and self.calls[-1][1]:  # `run` noted the call as a change just before it came here
            change, self.changes = self.changes, self.changes + 1
            if self.crash_at == change and not self.crash_after:
                raise PowerCut(argv)
        out = self._answer(argv, input=input, text=text, timeout=timeout)
        if change is not None and self.crash_at == change and self.crash_after:
            raise PowerCut(argv)
        if self.cut_after and argv[:len(self.cut_after)] == self.cut_after:
            self.cut_after = None
            raise PowerCut(argv)
        return out

    def _answer(self, argv, *, input, text, timeout):
        w = self.world
        if self.fail and argv[:len(self.fail)] == self.fail:
            return 1, "", "injected failure"
        if argv[:5] == ["findmnt", "-n", "-o", "SOURCE", "--target"] and argv[-1] != RESTORE_DISK:
            return (0, self.disk_source + "\n", "") if self.disk_source else (1, "", "")  # a directory of the test
        if argv[:3] == ["lsblk", "-J", "-b"] and self.disk_source and argv[-1] == self.disk_source:
            return 0, lsblk_out(node(self.disk_source, type_="crypt", fstype="btrfs", children=[
                node("/dev/vdz2", fstype="crypto_LUKS", label="atom-restore-backup", uuid=DISK_LUKS)])), ""
        if argv[0] == "logger":
            return 0, "", ""
        if argv == ["systemctl", "reboot"]:
            self.rebooted = True
            return 0, "", ""
        if argv[:3] == ["findmnt", "-J", "-M"]:
            return (0, fixture("fresh-findmnt-pool.json"), "") if self.pool_mounted else (1, "", "")
        if argv[0] == "mount":
            self.pool_mounted = True
            return 0, "", ""
        if argv[0] == "lslocks":  # recorded in the VM, 2026-12-05, while `rpm-ostree kargs` ran: the lock of ostree
            held = "rpm-ostree 3273 /sysroot/ostree/lock\n" if self.busy else ""
            return 0, held + "kwin_wayland 3525 /run/user/966/wayland-0.lock\n", ""
        if self.refusals and argv[0] == "rpm-ostree" and argv[1] in ("rebase", "install", "kargs") and len(argv) > 2:
            self.refusals -= 1  # the message of rpm-ostree, recorded in the VM, 2026-12-05
            return 1, "", "error: Transaction in progress: kargs --append=vmtest.busy=1 \n"
        if argv[:2] == ["rpm-ostree", "kargs"]:
            added = [a.split("=", 1)[1] for a in argv[2:] if a.startswith("--append=")]
            if added:
                self.kargs += " " + " ".join(added)
                self.staged = self.staged or NVIDIA
                return 0, "", ""
            return 0, self.kargs + "\n", ""
        if argv[:2] == ["rpm-ostree", "rebase"]:
            self.staged, self.staged_digest = argv[2], self.registry.get(argv[2], "")
            return 0, "", ""
        if argv[:3] == ["rpm-ostree", "install", "--idempotent"]:
            self.layered += [p for p in argv[3:] if p not in self.layered]
            self.staged = self.staged or NVIDIA
            return 0, "", ""
        if argv[:3] == ["ostree", "admin", "deploy"]:
            booted = json.loads(fixture("fresh-rpm-ostree-status.json"))["deployments"][0]
            serial = 2 + len(self.copies)
            ident = "%s-%s.%d" % (booted["osname"], booted["checksum"], serial)
            self.copies.append(dict(booted, id=ident, serial=serial, booted=False, pinned=False))
            return 0, "", ""
        if argv[:3] == ["ostree", "admin", "pin"]:
            self.copies[int(argv[3]) - 1 - bool(self.staged)]["pinned"] = True  # by its number, as `ostree admin` counts
            return 0, "", ""
        if argv[:3] == ["rpm-ostree", "status", "--json"]:
            status = json.loads(fixture("fresh-rpm-ostree-status.json"))
            if self.busy and not self.lock_only:  # recorded in the VM, 2026-12-05, while `rpm-ostree kargs` ran
                status["transaction"] = [self.busy[0], ":1.62", "/org/projectatomic/rpmostree1/default"]
            if self.booted_reference:
                for d in status["deployments"]:
                    d["container-image-reference"] = self.booted_reference
            if self.staged:
                booted = next(d for d in status["deployments"] if d.get("booted"))
                status["deployments"].insert(0, dict(booted, booted=False, staged=True,
                                                     **{"container-image-reference": self.staged,
                                                        "requested-packages": list(self.layered)}))
                if self.staged_digest is not None:
                    status["deployments"][0]["container-image-reference-digest"] = self.staged_digest or None
            status["deployments"][1 + bool(self.staged):1 + bool(self.staged)] = self.copies
            return 0, json.dumps(status), ""
        if argv[:3] == ["btrfs", "subvolume", "list"]:
            top = sorted((sv["id"], p[len(POOL) + 1:]) for p, sv in self.subvols.items()
                         if os.path.dirname(p) == POOL)
            return 0, "".join("ID %d gen 1 top level 5 path %s\n" % t for t in top), ""
        if argv[:3] == ["btrfs", "send", argv[2] if len(argv) > 2 else ""] and "|" in argv:
            src, dest = argv[2], argv[-1]
            target = dest + "/" + os.path.basename(src)
            shutil.copytree(w.path(src), w.path(target), symlinks=True)
            self._copy_owners(src, target)
            self._new(target, received="-" if self.receive_without_uuid else "recv-of-" + os.path.basename(src), ro=True)
            return 0, "", "At subvol " + os.path.basename(src)
        if argv[:3] == ["btrfs", "subvolume", "snapshot"]:
            shutil.copytree(w.path(argv[3]), w.path(argv[4]), symlinks=True)
            self._copy_owners(argv[3], argv[4])
            self._new(argv[4], parent=self.subvols[argv[3]]["uuid"], ro=argv[4] in self.readonly_snapshots)
            return 0, "", ""
        if argv[:3] == ["btrfs", "subvolume", "delete"]:
            shutil.rmtree(w.path(argv[3]))
            self.subvols.pop(argv[3], None)
            return 0, "Delete subvolume (no-commit): '%s'\n" % argv[3], ""
        if argv[:3] == ["btrfs", "subvolume", "create"]:
            os.mkdir(w.path(argv[3]))
            self._new(argv[3])
            return 0, "", ""
        if argv[:2] == ["mkdir", "-p"]:
            os.makedirs(w.path(argv[2]), exist_ok=True)
            return 0, "", ""
        if argv[0] == "rmdir":
            os.rmdir(w.path(argv[1]))
            return 0, "", ""
        if argv[0] in ("chattr", "chown", "chmod") and argv[1] != "-h":
            return 0, "", ""
        if argv[0] == "selinuxenabled":
            return (0 if self.selinux else 1), "", ""
        if argv[:2] == ["matchpathcon", "-n"]:  # the labels the fresh system's policy gives (recorded 2026-11-21)
            return 0, {"/var/home/tester/.cache": "system_u:object_r:cache_home_t:s0\n",
                       "/var/home/tester/VMs": "system_u:object_r:user_home_t:s0\n",
                       "/var/home/tester/.local/share/Steam/steamapps/common": "system_u:object_r:user_home_t:s0\n"}[argv[2]], ""
        if argv[0] == "chcon":
            return 0, "", ""
        if argv[:3] == ["ostree", "admin", "config-diff"]:
            return 0, self.fresh_diff, ""
        if argv[0] == "tar":
            for x in argv[1:]:
                assert not x.startswith("/") or x.startswith(w.root), "outside the test tree: %r" % argv
            proc = subprocess.run(argv, input=input, capture_output=True)
            return proc.returncode, proc.stdout if not text else proc.stdout.decode(), proc.stderr.decode()
        if argv[:4] == ["cp", "-a", "--no-target-directory", argv[3] if len(argv) > 3 else ""]:
            shutil.copy2(w.path(argv[3]), w.path(argv[4]), follow_symlinks=False)
            return 0, "", ""
        if argv[0] == "restorecon":
            self.restorecon.append(argv)
            if "-n" in argv:
                return 0, self.unlabeled, ""
            if self.relabel_fixes:
                self.unlabeled = ""
            return 0, "", ""
        if argv[:3] == ["btrfs", "inspect-internal", "rootid"]:  # the subvolume mounted there: at boot, the pool's name
            return 0, "%d\n" % self.subvols[POOL + {"/var/home": "/home", "/var": "/var"}[argv[3]]]["id"], ""
        if argv == ["findmnt", "-n", "-o", "SOURCE", "--target", RESTORE_DISK]:  # the disk as the person opened it (7.1)
            return 0, "/dev/mapper/atom-restore-backup\n", ""
        if argv[:2] == ["lsblk", "-J"] and argv[-1] == "/dev/mapper/atom-restore-backup":
            return 0, lsblk_out(node("/dev/mapper/atom-restore-backup", "crypt", fstype="btrfs", children=[
                node("/dev/sda2", "part", fstype="crypto_LUKS")])), ""
        if argv[:2] == ["flatpak", "remotes"]:
            return 0, "flathub\nfedora\n", ""
        if argv[:2] == ["flatpak", "list"]:
            return 0, "".join(a + "\n" for a in self.flatpaks), ""
        if argv[:2] == ["flatpak", "install"]:
            app = argv[-1].split("//")[0]
            if app in self.flatpak_fails:
                return 1, "", self.flatpak_error
            self.flatpaks.append(app)
            return 0, "", ""
        if argv[:2] == ["systemctl", "is-active"]:
            return 0, "active\n", ""
        if argv[0] in ("podman", "systemctl") or argv == ["rpm-ostree", "status"]:  # the report of C5
            return 0, "%s output\n" % argv[0], ""
        if argv == ["bluetoothctl", "list"]:  # no /var/lib/bluetooth/<address> and no adapter
            return 1, "", "No default controller available"
        if argv[:2] == ["du", "-sb"]:
            inodes = {}
            for root, _, names in os.walk(w.path(argv[2])):
                for n in names:
                    st = os.lstat(os.path.join(root, n))
                    inodes[st.st_ino] = st.st_size
            return 0, "%d\t%s\n" % (sum(inodes.values()), argv[2]), ""
        if argv[0] == "find" and argv[2:] == ["-printf", "%U %G %P\\0"]:
            top = argv[1]
            out = []
            for rel in sorted(fstree.walk_tree(w.path(top))):
                st = os.lstat(os.path.join(w.path(top), rel) if rel else w.path(top))
                uid, gid = self.owners.get(os.path.join(top, rel) if rel else top, (st.st_uid, st.st_gid))
                out.append("%d %d %s\0" % (uid, gid, rel))
            return 0, "".join(out), ""
        if argv[:4] == ["cp", "-a", "--reflink=auto", "--no-target-directory"]:
            src, dst = argv[4], argv[5]
            if os.path.isdir(w.path(src)) and not os.path.islink(w.path(src)):
                shutil.copytree(w.path(src), w.path(dst), symlinks=True)
            else:
                shutil.copy2(w.path(src), w.path(dst), follow_symlinks=False)
            if dst in self.short_copies:
                for root, _, names in sorted(os.walk(w.path(dst))):
                    if names:
                        os.remove(os.path.join(root, sorted(names)[0]))
                        break
            self._copy_owners(src, dst)
            return 0, "", ""
        if argv[:3] == ["rm", "-rf", "--one-file-system"]:
            if os.path.isdir(w.path(argv[3])) and not os.path.islink(w.path(argv[3])):
                shutil.rmtree(w.path(argv[3]))
            else:
                os.remove(w.path(argv[3]))
            return 0, "", ""
        if argv[:2] == ["chown", "-h"]:
            uid, gid = map(int, argv[2].split(":"))
            for p in argv[4:]:
                self.owners[p] = (uid, gid)
            return 0, "", ""
        if argv[:2] == ["semanage", "export"]:
            return 0, self.semanage, ""
        if argv[:3] == ["semanage", "import", "-f"]:
            with open(w.path(argv[3]), encoding="utf-8") as fh:
                self.semanage += fh.read()
            return 0, "", ""
        if argv[:2] == ["blkid", "-U"]:
            return (0, "/dev/x\n", "") if argv[2] in FRESH_UUIDS else (2, "", "")
        return super()._spawn(argv, input=input, text=text, timeout=timeout)


class RestoreWorld(World):
    def setUp(self):
        super().setUp()
        self.put("/run/ostree-booted")
        self.put("/etc/fstab", fixture("fresh-fstab"))
        self.put("/etc/passwd", TESTER_PASSWD)
        self.put("/etc/group", TESTER_GROUP)
        self.put("/proc/sys/kernel/random/boot_id", "boot-1\n")
        self.put("/proc/cmdline", "BOOT_IMAGE=x " + fixture("fresh-kargs.txt"))
        self.put(RESTORE_DISK + "/atom-restore/config.json", config_json(pool="/var/mnt/btr_pool", user="tester"))
        self.mkdir(RESTORE_DISK + "/bazzite_var/var." + RESTORE_STAMP)
        self.backup()

    def backup(self, home=RESTORE_HOME, reference=NVIDIA, version="44.20261012.1", digest=None, kargs=None, subvolumes=None,
               etc_diff="", etc_files=None, machine=None, passwd="", group="", layered=(), extra=None):
        """A `home` snapshot on the disk: the user's files and a bundle (E.2) with the excluded `.cache` (CoW) and
        `VMs` (no-CoW) of `tester`, which the snapshot does not contain (B4), and one of `var`."""
        self.put(home + "/tester/Documents/note.txt", "from the backup\n")
        files = {n: "x\n" for n in BUNDLE_REQUIRED}
        files["image.json"] = json.dumps({"reference": reference, "version": version, "digest": digest,
                                          "layered_requested": list(layered)})
        files["kargs.txt"] = kargs if kargs is not None else fixture("rpm-ostree-kargs.txt")
        files["machine.json"] = json.dumps(dict(machine or {}, user={"name": "tester", "uid": 1000, "gid": 1000,
                                                                      "home": "/home/tester"}))
        files.update({"etc-passwd": TESTER_PASSWD, "etc-group": TESTER_GROUP, "usr-lib-passwd": passwd, "usr-lib-group": group})
        files["subvolumes.json"] = json.dumps(subvolumes if subvolumes is not None else [
            {"subvolume": "home", "path": "tester/.cache", "id": 271, "nocow": False, "uid": TESTER_UID, "gid": TESTER_GID, "mode": 0o700},
            {"subvolume": "home", "path": "tester/VMs", "id": 272, "nocow": True, "uid": TESTER_UID, "gid": TESTER_GID, "mode": 0o755},
            {"subvolume": "var", "path": "lib/machines", "id": 273, "nocow": False, "uid": 0, "gid": 0, "mode": 0o700}])
        # the list as `capture` writes it for these subvolumes (E.23): an input of the readers under test
        files["differences.json"] = differences.differences_json(config.Config(user="tester"),
                                                                 json.loads(files["subvolumes.json"])).decode()
        files["etc-diff.txt"] = etc_diff
        files["etc.tar"] = etc_tar(etc_files or {})
        files.update(extra or {})  # files of the bundle a test adds, by name
        write_bundle(self, home, files)

    def restore(self, runner, answers=None, date=None, etc_take=None, etc_keep=None, var_keep=None,
                flatpak_skip=None, reboot=False, identity="new"):
        """`answers` are the lines typed, in order (True and False stand for "y" and "n"), then the end of input;
        None answers every question with "y". `asked` holds the questions without their `[y/n]` hints. `identity`
        answers the identity of the computer as `--identity` does (None: it is asked)."""
        answers = None if answers is None else list(answers)
        asked = []

        def ask(question):
            asked.append(question.split(" [")[0])
            if answers is None:
                return "r" if question.startswith("restore or copy?") else "y"
            if not answers:
                return None
            typed = answers.pop(0)
            return {True: "y", False: "n"}.get(typed, typed)
        ctx = self.make_ctx(runner)
        out = call(restore_system.cmd_restore_system, ctx, argparse.Namespace(backup_root=RESTORE_DISK, date=date, etc_take=etc_take,
                                                                                    etc_keep=etc_keep,
                                                                                    var_keep=var_keep,
                                                                                    flatpak_skip=flatpak_skip, reboot=reboot,
                                                                                    identity=identity),
                           line=ask)
        return out, asked

    def state(self):
        return json.loads(self.read(POOL + "/.atom-restore-restore/state.json"))
