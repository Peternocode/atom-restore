"""Phase C of `restore system`, after the reboot B9 (spec 7.7, E.21): the labels of what B7 took (C1), the system
Flatpaks the backup has and this system lacks (C2), the report (C5), and the commands of C4."""
from __future__ import annotations

import os
from typing import Callable, Dict, List, NamedTuple, Optional

from .blockdev import lsblk
from .bundle import Bundle
from .context import Context
from .errors import Failure
from .progress import Progress, Step, run_phase
from .restore_var import taken_paths


class Flatpak(NamedTuple):
    app: str
    origin: str
    branch: str


def parse_flatpak_list(text: str) -> List[Flatpak]:
    """`flatpak list --app --columns=application,origin,branch` (5.4): one application per line, tab-separated."""
    out = []
    for line in text.splitlines():
        fields = line.split("\t")
        if len(fields) >= 3 and fields[0].strip():
            out.append(Flatpak(fields[0].strip(), fields[1].strip(), fields[2].strip()))
    return out


def _lines(ctx: Context, argv: List[str]) -> List[str]:
    res = ctx.runner.run(argv, check=False)
    return [line.strip() for line in res.stdout.splitlines() if line.strip()] if res.returncode == 0 else []


def c1_step(ctx: Context, progress: Progress) -> Step:
    """C1: the directories B7 took get the labels of this system's policy (they came with the backup's)."""
    paths = ["/var/" + d for d in sorted(taken_paths(progress))]

    def plan() -> List[str]:
        return ["relabel what B7 took from the backup: restorecon -R %s" % " ".join(paths)] if paths else []

    def apply() -> Dict[str, List[str]]:
        ctx.runner.run(["restorecon", "-R"] + paths, mutating=True)
        return {"relabelled": paths}

    def verify() -> bool:
        res = ctx.runner.run(["restorecon", "-n", "-R", "-v"] + paths, check=False)
        return res.returncode == 0 and not res.stdout.strip()

    return Step("C1", plan, apply, verify)


def c2_step(ctx: Context, progress: Progress, bundle: Bundle) -> Step:
    """C2: install the system Flatpaks of the backup that are missing here, unless B7 took `lib/flatpak`."""
    taken = "lib/flatpak" in taken_paths(progress)
    recorded = [] if taken or not bundle.has("flatpak-system.txt") else parse_flatpak_list(bundle.read_text("flatpak-system.txt"))
    remotes = set(_lines(ctx, ["flatpak", "remotes", "--system", "--columns=name"])) if recorded else set()

    def missing() -> List[Flatpak]:
        here = set(_lines(ctx, ["flatpak", "list", "--system", "--app", "--columns=application"]))
        return [f for f in recorded if f.app not in here]

    def installable() -> List[Flatpak]:
        return [f for f in missing() if f.origin in remotes]

    def plan() -> List[str]:
        todo = missing()
        if not todo:
            return []
        lines = ["install the system Flatpaks of the backup that this system lacks (7.7): %d" % len(todo)]
        lines += ["%s from %s, branch %s" % (f.app, f.origin, f.branch) for f in todo if f.origin in remotes]
        lines += ["%s: its remote %s is not configured here, not installed" % (f.app, f.origin)
                  for f in todo if f.origin not in remotes]
        return lines

    def apply() -> Dict[str, List[str]]:
        failed, todo = [], installable()
        for f in todo:
            res = ctx.runner.run(["flatpak", "install", "--system", "--noninteractive", "-y", f.origin,
                                  "%s//%s" % (f.app, f.branch)], mutating=True, check=False)
            if res.returncode != 0:
                failed.append(f.app)
        if failed:
            raise Failure("flatpak could not install %s (it needs the network); run the command again to retry"
                          % ", ".join(failed))
        return {"installed": [f.app for f in todo]}

    def verify() -> bool:
        return not installable()

    return Step("C2", plan, apply, verify)


REPORT = (("failed units", ["systemctl", "--failed", "--no-legend", "--plain"]),
          ("deployments", ["rpm-ostree", "status"]),
          ("system Flatpaks", ["flatpak", "list", "--system", "--app", "--columns=application"]),
          ("rootful containers", ["podman", "ps", "-a", "--format", "{{.Names}}  {{.Status}}"]))


def report(ctx: Context, progress: Progress) -> None:
    """C5: what the person checks after a restore, in one place."""
    print("Report (7.7, C5):")
    for title, argv in REPORT:
        res = ctx.runner.run(argv, check=False)
        lines = res.stdout.splitlines() if res.returncode == 0 else ["(%s failed)" % " ".join(argv[:2])]
        print("  %s:%s" % (title, "" if lines else " none"))
        for line in lines:
            print("    " + line)
    progress.record("C5", reported=True)


HAND_MOUNT = "/run/media/backup"  # where the lines of C4 open a disk that `--device` closed again (E.21)


def c4_lines(ctx: Context, backup_root: str, device: Optional[str] = None) -> List[str]:
    """C4, printed: the restore runs from the disk, and `disk adopt` needs it closed (7.7). `device`: the run opened
    the disk itself and closes it at its end, so the lines open it again first."""
    if device:
        real = os.path.realpath(device)
        return (["Step C4 (7.7), by hand: back up from this system to the same disk (install from it, then adopt it "
                 "closed):",
                 "  sudo mkdir -p %s && sudo cryptsetup open %s smartsnap-backup && sudo mount /dev/mapper/smartsnap-backup "
                 "%s" % (HAND_MOUNT, real, HAND_MOUNT)]
                + _c4_rest(HAND_MOUNT, "smartsnap-backup", real))
    source = ctx.runner.run(["findmnt", "-n", "-o", "SOURCE", "-M", backup_root], check=False).stdout.strip()
    mapping, device = source.rsplit("/", 1)[-1] or "<mapping>", "<device>"
    if source.startswith("/dev/"):
        try:
            below = [e for e in lsblk(ctx, source, inverse=True) if e.fstype == "crypto_LUKS"]
        except Failure:
            below = []
        device = below[0].path if below else device
    return (["Step C4 (7.7), by hand: back up from this system to the same disk (the restore runs from it, and "
             "adopting it needs it closed):"]
            + _c4_rest(backup_root, mapping, device))


def _c4_rest(backup_root: str, mapping: str, device: str) -> List[str]:
    return ["  sudo %s/smartsnap/smartsnap install --enable-timers" % backup_root,
            "  sudo umount %s && sudo cryptsetup close %s" % (backup_root, mapping),
            "  sudo smartsnap disk adopt %s" % device,
            "  sudo smartsnap send      (its first transfer of home is incremental)"]


def run_phase_c(ctx: Context, progress: Progress, bundle: Bundle, ask: Callable[[str], bool],
                backup_root: str, device: Optional[str] = None) -> Optional[int]:
    run_phase(ctx, progress, "Phase C, after the reboot", [c1_step(ctx, progress), c2_step(ctx, progress, bundle)], ask)
    report(ctx, progress)
    print("Step C3 (container recipes) is deferred (7.7).")
    for line in c4_lines(ctx, backup_root, device):
        print(line)
    return None
