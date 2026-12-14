"""Phase C of `restore system`, after the reboot B9 (spec 7.7, E.21): the labels of what B7 took (C1), the system
Flatpaks the backup has and this system lacks (C2), the report (C5), and the commands of C4."""
from __future__ import annotations

import dataclasses
import os
from typing import Callable, Dict, List, NamedTuple, Optional, Set

from . import NAME
from .blockdev import holder_of
from .bundle import Bundle
from . import bundle as names
from .context import Context, selinux_enabled
from .errors import Failure, PreconditionError
from .parsers import parse_would_relabel
from .runner import full_disk_note
from .progress import Progress, Step, confirm_choices, run_phase
from .restore_var import flatpak_from_backup, var_restored
from .ui import LineReader

SWITCHES = "flatpak_switches"  # in the state: the applications skipped at the template of C2, once confirmed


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
    """The lines a read of the system prints; a read that fails stops the step, it is not an empty list (ADR-0123)."""
    res = ctx.runner.run(argv, check=False)
    if res.returncode != 0:
        raise PreconditionError("cannot read the system Flatpaks: `%s` failed (exit %d)%s; nothing was installed; run the "
                                "restore again" % (" ".join(argv), res.returncode, ": " + res.stderr.strip() if res.stderr.strip() else ""))
    return [line.strip() for line in res.stdout.splitlines() if line.strip()]


def c1_step(ctx: Context, progress: Progress) -> Step:
    """C1: the var that B7 put in place gets the labels of this system's policy (it came with the backup's); `-x`
    stays in `var`, not in the subvolumes mounted below it (`/var/home`)."""
    paths = ["/var"] if var_restored(progress) else []

    def plan() -> List[str]:
        return ["relabel the var of the backup: restorecon -R -x /var"] if paths else []

    def apply() -> Dict[str, List[str]]:  # not reached without SELinux: verify finds the step done
        ctx.runner.run(["restorecon", "-R", "-x"] + paths, mutating=True, what="relabelling var")
        return {"relabelled": paths}

    left: List[str] = []

    def verify() -> bool:
        if not selinux_enabled(ctx):
            return True
        res = ctx.runner.run(["restorecon", "-n", "-R", "-x", "-v"] + paths, check=False, what="checking the labels of var")
        left[:] = parse_would_relabel(res.stdout)
        if res.returncode != 0:
            left.append("restorecon failed, exit %d" % res.returncode)
        return not left

    def why() -> str:
        return "%d left, the first: %s" % (len(left), "; ".join(left[:3])) if left else ""

    return Step("C1", plan, apply, verify, why)


@dataclasses.dataclass
class FlatpakPlan:
    """C2 (7.7): the system Flatpaks of the backup that this system lacks. The installable ones are the items of the
    template of section 8, installed by default; one whose remote is not configured here is listed only."""
    recorded: List[Flatpak]
    remotes: Set[str]
    skip: Set[str]

    def missing(self, here: Set[str]) -> List[Flatpak]:
        return [f for f in self.recorded if f.app not in here]

    def items(self, here: Set[str]) -> List[Flatpak]:
        return [f for f in self.missing(here) if f.origin in self.remotes]

    def taken(self, here: Set[str]) -> List[Flatpak]:
        return [f for f in self.items(here) if f.app not in self.skip]


def flatpak_plan(ctx: Context, progress: Progress, bundle: Bundle, skip: Optional[List[str]]) -> FlatpakPlan:
    """Nothing when B7 brought the backup's `lib/flatpak`. `skip` (`--flatpak-skip`) over the answers of earlier
    runs; an application that the backup's list does not have stops the run (exit 3), as a flag of B6 or B7 does."""
    if flatpak_from_backup(progress):
        if skip:
            print("--flatpak-skip is not applied: B7 brought the backup's lib/flatpak, so C2 installs nothing")
        return FlatpakPlan([], set(), set())
    recorded = parse_flatpak_list(bundle.read_text(names.FLATPAK_SYSTEM)) if bundle.has(names.FLATPAK_SYSTEM) else []
    unknown = sorted(set(skip or []) - {f.app for f in recorded})
    if unknown:
        raise PreconditionError("--flatpak-skip %s: not among the system Flatpaks of the backup" % " ".join(unknown))
    remotes = set(_lines(ctx, ["flatpak", "remotes", "--system", "--columns=name"])) if recorded else set()
    return FlatpakPlan(recorded, remotes, set(progress.state.get(SWITCHES) or []) | set(skip or []))


def installed_flatpaks(ctx: Context) -> Set[str]:
    return set(_lines(ctx, ["flatpak", "list", "--system", "--app", "--columns=application"]))


def format_c2(plan: FlatpakPlan, here: Set[str]) -> List[str]:
    """The lines of C2 and the table of its template."""
    todo = plan.missing(here)
    if not todo:
        return []
    lines = ["install the system Flatpaks of the backup that this system lacks (7.7): %d" % len(todo)]
    items = plan.items(here)
    lines += ["%d %-7s  %s from %s, branch %s" % (n, "skip" if f.app in plan.skip else "install", f.app, f.origin,
                                                   f.branch) for n, f in enumerate(items, 1)]
    lines += ["%s: its remote %s is not configured here, not installed" % (f.app, f.origin)
              for f in todo if f.origin not in plan.remotes]
    if items:
        lines.append("switch an application by its number at the question, or with --flatpak-skip APP")
    return lines


FLATPAK_DIR = "/var/lib/flatpak"  # where `flatpak install --system` writes


def c2_step(ctx: Context, plan: FlatpakPlan) -> Step:
    """C2: install the Flatpaks of the plan that are not skipped."""

    def apply() -> Dict[str, List[str]]:
        failed, todo = [], plan.taken(installed_flatpaks(ctx))
        for f in todo:
            res = ctx.runner.run(["flatpak", "install", "--system", "--noninteractive", "-y", f.origin,
                                  "%s//%s" % (f.app, f.branch)], mutating=True, check=False,
                                 what="installing %s" % f.app)
            if res.returncode != 0:
                failed.append(f.app)
                full = full_disk_note(res.stderr, FLATPAK_DIR)
                if full:  # the others would fail the same way
                    raise Failure("flatpak could not install %s%s" % (f.app, full))
        if failed:
            raise Failure("flatpak could not install %s (it needs the network); run the command again to retry"
                          % ", ".join(failed))
        return {"installed": [f.app for f in todo], "skipped": sorted(plan.skip)}

    return Step("C2", lambda: format_c2(plan, installed_flatpaks(ctx)), apply,
                lambda: not plan.taken(installed_flatpaks(ctx)))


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
                 f"  sudo mkdir -p %s && sudo cryptsetup open %s {NAME}-backup && sudo mount /dev/mapper/{NAME}-backup "
                 "%s" % (HAND_MOUNT, real, HAND_MOUNT)]
                + _c4_rest(HAND_MOUNT, f"{NAME}-backup", real))
    holder = holder_of(ctx, backup_root)
    mapping = holder.source.rsplit("/", 1)[-1] if holder else "<mapping>"
    device = holder.luks.path if holder and holder.luks else "<device>"
    return (["Step C4 (7.7), by hand: back up from this system to the same disk (the restore runs from it, and "
             "adopting it needs it closed):"]
            + _c4_rest(backup_root, mapping, device))


def _c4_rest(backup_root: str, mapping: str, device: str) -> List[str]:
    return [f"  sudo %s/{NAME}/{NAME} install --enable-timers" % backup_root,
            "  sudo umount %s && sudo cryptsetup close %s" % (backup_root, mapping),
            f"  sudo {NAME} disk adopt %s" % device,
            f"  sudo {NAME} send      (its first transfer of home is incremental)"]


TITLE = "Phase C, after the reboot"


def run_phase_c(ctx: Context, progress: Progress, bundle: Bundle, line: LineReader, ask: Callable[[str], bool],
                backup_root: str, device: Optional[str] = None, skip: Optional[List[str]] = None) -> Optional[int]:
    """C1 and C2 under one confirmation: the template of section 8 when C2 has Flatpaks to choose from, else one
    question; then the report and the lines of C4."""
    plan = flatpak_plan(ctx, progress, bundle, skip)
    c1, c2 = c1_step(ctx, progress), c2_step(ctx, plan)
    items = [] if progress.done("C2") else plan.items(installed_flatpaks(ctx))
    if items:
        def show() -> List[str]:
            out = [TITLE + ":"]
            for step in (c1, c2):
                lines = [] if progress.done(step.name) else step.plan()
                out += ["  %s  %s" % (step.name, lines[0])] + ["        " + x for x in lines[1:]] if lines else []
            return out

        def toggle(n: int) -> None:
            plan.skip ^= {items[n - 1].app}
        confirm_choices(progress, SWITCHES, line, len(items), show, toggle, bool(skip), "phase C", "--flatpak-skip APP")
        progress.state[SWITCHES] = sorted(plan.skip)
        progress.save()
        run_phase(ctx, progress, TITLE, [c1, c2], None)
    else:
        run_phase(ctx, progress, TITLE, [c1, c2], ask)
    report(ctx, progress)
    print("Step C3 (container recipes) is deferred (7.7).")
    for line in c4_lines(ctx, backup_root, device):
        print(line)
    return None
