"""Phase A of `restore system`, the operating system (spec 7.3, E.21): the image name, the version, the layered
packages and the kernel arguments of the backup, then the reboot A6 and its check.
"""
from __future__ import annotations

import time
from typing import Any, Callable, Dict, List, Optional

from .bundle import Bundle
from . import bundle as names
from .context import Context
from .differences import INSTALL_BOUND_KARGS
from .errors import EXIT_OK, Failure, PreconditionError, VerificationError
from .parsers import (image_name, parse_lock_holders, parse_rpm_ostree_deployments, parse_rpm_ostree_status,
                      parse_rpm_ostree_transaction)
from .continuation import boot_id, want_reboot
from .progress import ABANDON_HINT, Progress, Step, run_phase



# --- the steps ---------------------------------------------------------------------

SYSROOT_LOCK = "/sysroot/ostree/lock"  # held by every tool built on libostree while it changes the system (ADR-0112)
BUSY_TEXT = "Transaction in progress"  # rpm-ostree's refusal of a second change
REPEAT_EVERY = 300  # seconds between two lines "still waiting"


def busy_with(ctx: Context) -> Optional[str]:
    """What the system is busy with, in words, or None. Asks the lock the tools share (rpm-ostree, ostree admin, bootc
    all take it) and, for the name of the change, the daemon of rpm-ostree; neither names an update service (E.10)."""
    held = parse_lock_holders(ctx.runner.run(["lslocks", "-n", "-o", "COMMAND,PID,PATH", "--notruncate"]).stdout,
                              SYSROOT_LOCK)
    change = parse_rpm_ostree_transaction(ctx.runner.run(["rpm-ostree", "status", "--json"]).stdout)
    if held or change:
        return ", ".join(held + ([change] if change else []))
    return None


def wait_idle(ctx: Context) -> None:
    """Wait while the system makes a change of its own (10.4 step 1, ADR-0112): the tools make one at a time. There
    is no limit: the time of an update is the network's. A line says so at once and then every REPEAT_EVERY seconds;
    Ctrl+C ends the wait with nothing written."""
    start = last = time.monotonic()
    said = False
    while True:
        busy = busy_with(ctx)
        if busy is None or ctx.runner.dry_run:
            return
        now = time.monotonic()
        if not said or now - last >= REPEAT_EVERY:
            print("The system is making a change of its own (%s; an update?): waiting for it to end%s." % (
                busy, ", %d minutes so far" % ((now - start) // 60) if said else ""))
            last, said = now, True
        time.sleep(5)


def change(ctx: Context, argv: List[str], what: Optional[str] = None) -> None:
    """A command of rpm-ostree or `ostree admin` that changes the deployments, once the system is idle; again when
    a change of the system began in between. `what`: the step, when it downloads or builds (ADR-0115)."""
    for last in (False, False, True):
        wait_idle(ctx)
        try:
            ctx.runner.run(argv, mutating=True, what=what, writes="/sysroot")
            return
        except Failure as exc:
            if last or BUSY_TEXT not in str(exc):
                raise


def booted_deployment(ctx: Context) -> Dict[str, Any]:
    """What `rpm-ostree status` says of the booted deployment (`parse_rpm_ostree_status`): the one place that asks
    it during a restore (architecture review, 2026-11-23)."""
    return parse_rpm_ostree_status(ctx.runner.run(["rpm-ostree", "status", "--json"]).stdout)


def current_kargs(ctx: Context) -> str:
    """The kernel arguments of the booted deployment, as `rpm-ostree kargs` prints them (A5, the whole difference)."""
    return ctx.runner.run(["rpm-ostree", "kargs"]).stdout


def rpm_ostree_status(ctx: Context) -> Dict[str, Any]:
    """`{"deployments": [...]}` of `rpm-ostree status --json`, each deployment checked by the parser."""
    return {"deployments": parse_rpm_ostree_deployments(ctx.runner.run(["rpm-ostree", "status", "--json"]).stdout)}


def pending_deployment(status: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The deployment the next boot starts when it is not the booted one (staged or simply first in the list)."""
    deps = status.get("deployments", [])
    return deps[0] if deps and not deps[0].get("booted") else None


def kargs_tokens(text: str) -> List[str]:
    return text.split()


def karg_key(token: str) -> str:
    return token.split("=", 1)[0]


def missing_kargs(recorded: str, current: str) -> List[str]:
    """Arguments of the backup that the system does not have, without those bound to an installation (A5)."""
    now = set(kargs_tokens(current))
    return [t for t in kargs_tokens(recorded) if t not in now and karg_key(t) not in INSTALL_BOUND_KARGS]


def version_reference(reference: str, version: str) -> str:
    """The reference of one build: the tag `stable` at `44.20261012.1` becomes `stable-44.20261012.1` (E.21)."""
    last = reference.rsplit("/", 1)[-1]
    if ":" in last:
        base, tag = reference.rsplit(":", 1)
        return "%s:%s-%s" % (base, tag, version)
    return "%s:%s" % (reference, version)


class PhaseA:
    def __init__(self, ctx: Context, bundle: Bundle) -> None:
        self.ctx, self.bundle = ctx, bundle
        self.recorded = bundle.read_json(names.IMAGE)
        self.booted = booted_deployment(ctx)

    def check_image(self) -> None:
        """A2: the image name must be the same (2.2)."""
        old, new = image_name(self.recorded["reference"]), image_name(self.booted["reference"])
        if old != new:
            raise PreconditionError("the backup is of %s, this system runs %s; a restore across images is not "
                                    "supported (spec 2.2). Install %s first" % (old, new, old))

    def versions_differ(self) -> bool:
        return self.recorded.get("version") != self.booted.get("version")

    def _current_kargs(self) -> str:
        return current_kargs(self.ctx)

    def _requested(self) -> List[str]:
        deps = rpm_ostree_status(self.ctx).get("deployments", [])
        return list(deps[0].get("requested-packages", [])) if deps else []

    def steps(self, rebase: bool) -> List[Step]:
        ctx, rec = self.ctx, self.recorded
        target = version_reference(rec["reference"], rec.get("version") or "")

        def a3_plan() -> List[str]:
            if not rebase:
                return []
            return ["rebase to the recorded version %s (now %s): rpm-ostree rebase %s"
                    % (rec.get("version"), self.booted.get("version"), target)]

        def a3_apply() -> Dict[str, Any]:
            change(ctx, ["rpm-ostree", "rebase", target], "downloading and deploying %s" % target)
            return {"reference": target, "moving": rec["reference"]}

        def a3_verify() -> bool:
            if not rebase:
                return True
            pending = pending_deployment(rpm_ostree_status(ctx))
            dep = pending or next(d for d in rpm_ostree_status(ctx)["deployments"] if d.get("booted"))
            if dep.get("container-image-reference") != target:
                return False
            digest = dep.get("container-image-reference-digest")
            if rec.get("digest") and digest != rec["digest"]:  # the tag of the build now names other content
                raise VerificationError(
                    "%s is staged with the digest %s, but the backup recorded %s: the tag now names another build. "
                    "Nothing else was changed; `rpm-ostree cleanup -p` removes the staged deployment"
                    % (target, digest or "(none shown)", rec["digest"]))
            return True

        wanted_pkgs = list(rec.get("layered_requested") or [])

        def a4_missing() -> List[str]:
            have = set(self._requested())
            return [p for p in wanted_pkgs if p not in have]

        def a4_plan() -> List[str]:
            missing = a4_missing()
            return ["layer the recorded packages: rpm-ostree install --idempotent %s" % " ".join(missing)] if missing else []

        def a4_apply() -> Dict[str, Any]:
            missing = a4_missing()
            change(ctx, ["rpm-ostree", "install", "--idempotent"] + missing, "layering %s" % " ".join(missing))
            return {"packages": missing}

        recorded_kargs = self.bundle.read_text(names.KARGS)

        def a5_missing() -> List[str]:
            return missing_kargs(recorded_kargs, self._current_kargs())

        def a5_plan() -> List[str]:
            missing = a5_missing()
            if not missing:
                return []
            extra = [t for t in kargs_tokens(self._current_kargs())
                     if t not in kargs_tokens(recorded_kargs) and karg_key(t) not in INSTALL_BOUND_KARGS]
            lines = ["add kernel arguments: %s" % " ".join(missing)]
            if extra:
                lines.append("present now and not in the backup, left as they are: %s" % " ".join(extra))
            return lines

        def a5_apply() -> Dict[str, Any]:
            missing = a5_missing()
            change(ctx, ["rpm-ostree", "kargs"] + ["--append=%s" % t for t in missing])
            return {"kargs": missing}

        return [Step("A3", a3_plan, a3_apply, a3_verify),
                Step("A4", a4_plan, a4_apply, lambda: not a4_missing()),
                Step("A5", a5_plan, a5_apply, lambda: not a5_missing())]


def moving_tag_lines(progress: Progress) -> List[str]:
    """After A3 the system sits on the tag of one build, which never moves, so the automatic updates find nothing
    (10.4 step 2). The lines that say so and give the command back to the moving tag; not run: it is a download."""
    moving = progress.data("A3").get("moving")
    if not moving:
        return []
    return ["The system was put on one build (%s), so its automatic updates find nothing new." % progress.data("A3")["reference"],
            "To follow the updates again (a download, so when you choose): sudo rpm-ostree rebase %s" % moving]


def verify_a6(ctx: Context, progress: Progress) -> None:
    """After the reboot of phase A: the staged deployment is the booted one, with the arguments and packages."""
    cmdline = kargs_tokens(ctx.host.read_text("/proc/cmdline") or "")
    missing = [t for t in progress.data("A5").get("kargs", []) if t not in cmdline]
    booted = booted_deployment(ctx)
    missing += [p for p in progress.data("A4").get("packages", []) if p not in booted["layered_requested"]]
    reference = progress.data("A3").get("reference")
    if reference and booted["reference"] != reference:
        missing.append(reference)
    if missing:
        raise VerificationError("after the reboot the system does not have what phase A staged: %s; `rpm-ostree "
                                "status` shows which deployment was booted\n%s" % (" ".join(missing), ABANDON_HINT))
    progress.record("A6", verified="booted deployment has the changes of phase A")


def _dry_run_after_a(ctx: Context, phase_a: "PhaseA", planned: bool) -> Optional[int]:
    """A dry run goes on to phase B only when phase A would neither change the system nor reboot it, because B6
    compares /etc with the system that phase A leaves (7.2, E.21)."""
    if planned or phase_a.versions_differ():
        print("(dry run: phases B and C are planned after phase A and its reboot)")
        return EXIT_OK
    if pending_deployment(rpm_ostree_status(ctx)):
        print("(dry run: a deployment is staged for the next boot; phases B and C are planned after that reboot)")
        return EXIT_OK
    print("(dry run: phase A has nothing to do; phase B follows without a reboot)")
    return None


def run_phase_a(ctx: Context, progress: Progress, bundle: Bundle, ask: Callable[[str], bool],
                before_reboot: Callable[[], None]) -> Optional[int]:
    """Phase A; an exit code when the run ends here (a reboot is needed, or a dry run), None to go on."""
    phase_a = PhaseA(ctx, bundle)
    phase_a.check_image()
    if progress.done("A6"):
        return None
    if not progress.done("A3") and "rebase" not in progress.state:
        rebase = False
        if phase_a.versions_differ():
            print("The backup ran %s, this system runs %s." % (phase_a.recorded.get("version"), phase_a.booted.get("version")))
            rebase = not ctx.runner.dry_run and getattr(ask, "choice", ask)(  # a choice, not a go-ahead (ADR-0132)
                "Go back to the version of the backup (a download of what this system lacks, up to the whole image)?")
        progress.state["rebase"] = rebase
    after = progress.state.get("reboot", {})
    rebooted = after.get("after") == "A" and after.get("boot_id") != boot_id(ctx)
    applied = run_phase(ctx, progress, "Phase A, the operating system", phase_a.steps(progress.state["rebase"]), ask)
    if ctx.runner.dry_run:
        return _dry_run_after_a(ctx, phase_a, applied)
    pending = pending_deployment(rpm_ostree_status(ctx))
    if applied or (pending and not rebooted):
        before_reboot()
        return want_reboot(ctx, progress, "A", ask)
    if progress.state.get("reboot", {}).get("after") == "A":
        verify_a6(ctx, progress)
        if pending:
            print("The system has prepared an update of its own since the reboot; it starts at the next boot.")
    else:
        progress.record("A6", skipped="nothing staged")
    return None
