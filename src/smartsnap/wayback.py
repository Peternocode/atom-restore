"""The way back of a restore (spec 7.2, ADR-0106, ADR-0108): a pinned copy of the booted deployment made before the
first write (step A0), how to return to it, and the check of the outcome after the last reboot (C6)."""
from __future__ import annotations

import json
import os
import shlex
import stat
from typing import Any, Callable, Dict, List, Optional

from . import store
from .context import Context
from .errors import PreconditionError
from .files import atomic_write
from .progress import Progress, Step, prepare_continuation, record_directory, run_phase
from .restore_os import change, rpm_ostree_status, wait_idle
from .text import human_size, stored_time

STEP = "A0"
KEY = "wayback"  # in the state: the copy, the failed units before the restore, the deployment expected to boot
OUTCOME = "outcome.json"
NOT_CHECKED = "the screen, sound, the applications and your files are not checked; whether the system can be used is for you to judge"


def deployments(ctx: Context) -> List[Dict[str, Any]]:
    return rpm_ostree_status(ctx)["deployments"]


def failed_units(ctx: Context) -> List[str]:
    res = ctx.runner.run(["systemctl", "--failed", "--no-legend", "--plain"])
    return sorted(line.split()[0] for line in res.stdout.splitlines() if line.split())


def _find(ctx: Context, ident: Optional[str]) -> Optional[int]:
    """The index of a deployment, as `ostree admin` counts them: the order of `rpm-ostree status`."""
    return next((n for n, d in enumerate(deployments(ctx)) if d.get("id") == ident), None)


def return_lines(ctx: Context, progress: Progress) -> List[str]:
    """How to put the system back as it was before the restore: said before the first write, and again at the end."""
    pool = os.path.dirname(progress.directory)  # the pool of the record (there is no configuration on a fresh system)
    copy = (progress.state.get(KEY) or {}).get("copy")
    number = _find(ctx, copy) if copy else None
    entry = ("the entry that ends in (ostree:%d), the pinned copy" % number if number is not None
             else "the entry of the pinned copy (its number is said before each restart)")
    lines = ["To go back to the system as it was before this restore:",
             "  1. restart; the boot menu waits one second only: press the Up arrow again and again while the computer "
             "starts, until the menu stays (not Esc)",
             "     then take %s" % entry,
             "  2. there, make it the one that starts from now on: sudo ostree admin set-default %s"
             % ("<its number>" if number is None else number)]
    kept = [(name, progress.state["exchange_" + name]["aside"]) for name in ("home", "var")
            if progress.state.get("exchange_" + name)]
    back = kept or [(name, "%s/%s.before-restore.<time>" % (pool, name)) for name in ("home", "var")]
    for n, (name, aside) in enumerate(back, 3):
        lines.append("  %d. put %s back: sudo mv -T --exchange %s %s" % (n, name, shlex.quote("%s/%s" % (pool, name)), aside))
    lines.append("  %d. restart" % (3 + len(back)))
    return lines


def step(ctx: Context, progress: Progress) -> Step:
    def made() -> Optional[Dict[str, Any]]:
        ident = (progress.state.get(KEY) or {}).get("copy")
        return next((d for d in deployments(ctx) if d.get("id") == ident), None) if ident else None

    def plan() -> List[str]:
        size = progress.state.get("difference_size") or {}
        weight = (["this restore puts %s from the backup in place of this system and sets %s of what is here aside"
                   % (human_size(size.get("taken", 0)), human_size(size.get("aside", 0)))] if size else [])
        return ["keep the system as it is now: a copy of the booted deployment, pinned in the boot menu "
                "(ostree admin deploy, ostree admin pin)"] + weight + return_lines(ctx, progress)

    def candidates(known: List[Any], os_name: str, commit: str) -> List[Dict[str, Any]]:
        """What the system holds that the first run did not know and that is a copy of this commit (ADR-0121)."""
        return [d for d in deployments(ctx) if d.get("id") not in known and d.get("osname") == os_name
                and d.get("checksum") == commit]

    def apply() -> Dict[str, Any]:
        prepare_continuation(ctx, progress)  # before the copy, so that the copy inherits the entry (ADR-0118)
        copy = made()
        if copy is None:
            booted = next(d for d in deployments(ctx) if d.get("booted"))
            os_name, commit = booted["osname"], booted["checksum"]
            if "known" not in progress.state.get(KEY, {}):  # the intent, before the command (ADR-0121)
                progress.state[KEY] = {"known": [d.get("id") for d in deployments(ctx)], "osname": os_name,
                                       "checksum": commit, "failed_before": failed_units(ctx)}
                progress.save()
            known = progress.state[KEY]["known"]
            found = candidates(known, os_name, commit)  # a rerun after a crash between the command and its record
            if not found:
                origin = "/sysroot/ostree/deploy/%s/deploy/%s.%d.origin" % (os_name, commit, booted["serial"])
                change(ctx, ["ostree", "admin", "deploy", "--os=" + os_name, "--origin-file=" + origin,
                             "--karg-proc-cmdline", "--retain", "--not-as-default", commit])
                found = candidates(known, os_name, commit)
            if len(found) != 1:  # ADR-0122: nothing is guessed
                raise PreconditionError(
                    "the copy this restore made was not found among the deployments of the system" if not found else
                    "%d deployments of the system look like the copy this restore made (the same commit, not there "
                    "before it began): %s; remove the one that is not this restore's with `sudo ostree admin "
                    "undeploy <number>`, then run the restore again" % (len(found), ", ".join(str(d.get("id")) for d in found)))
            copy = found[0]
            progress.state[KEY]["copy"] = copy["id"]
            progress.save()
        if not copy.get("pinned"):
            wait_idle(ctx)  # first: a change of the system moves the numbers
            ctx.runner.run(["ostree", "admin", "pin", str(_find(ctx, copy["id"]))], mutating=True)
        return {"copy": copy["id"]}

    def verify() -> bool:
        copy = made()
        return bool(copy and copy.get("pinned"))

    return Step(STEP, plan, apply, verify)


def keep_current(ctx: Context, progress: Progress, ask: Callable[[str], bool]) -> None:
    """A0, before anything of the system is written. A restore begun without it gets no copy: it would not be clean."""
    if progress.done(STEP):
        return
    if progress.state.get("steps"):
        progress.record(STEP, skipped="the restore had begun without it")
        return
    wait_idle(ctx)  # an update being made now is a deployment that waits when it ends
    waits = any(d.get("staged") for d in deployments(ctx)) or not deployments(ctx)[0].get("booted")
    if waits and not ctx.runner.dry_run:
        raise PreconditionError("another deployment waits for the next boot (an update?); restart first, then run the "
                                "restore again")
    run_phase(ctx, progress, "Before the restore, the way back", [step(ctx, progress)], lambda _: ask("Make the copy?"))


def finished_restore(ctx: Context) -> Optional[str]:
    """The line to say when the recorded restore is finished (its `outcome.json` is there), else None. It needs no
    disk and no passphrase (ADR-0118), so the record is looked for where it is known before the disk is read
    (`record_directory`)."""
    found = record_directory(ctx, OUTCOME)
    if found is None:
        return None
    real, shown = found
    try:
        with open(os.path.join(real, "state.json"), encoding="utf-8") as fh:
            date = " of %s" % str(json.load(fh).get("started", ""))[:10]
    except (OSError, ValueError, AttributeError):
        date = ""
    return "the restore%s is finished; nothing to continue (its record is in %s; move it away to restore again)" \
        % (date, shown)


def unrecorded_copies(ctx: Context, progress: Progress) -> List[str]:
    """The ids of deployments of the commit A0 copied that were not there before it and are not its recorded copy and
    not pinned: what a crash between `ostree admin deploy` and its record can leave (ADR-0121). They are said, not
    removed."""
    state = progress.state.get(KEY) or {}
    if "known" not in state:
        return []
    return [d["id"] for d in deployments(ctx)
            if d.get("id") not in state["known"] + [state.get("copy")] and not d.get("pinned")
            and d.get("osname") == state.get("osname") and d.get("checksum") == state.get("checksum")]


def say_unrecorded_copies(ctx: Context, progress: Progress, indent: str = "") -> None:
    found = unrecorded_copies(ctx, progress)
    if found:
        print("%sA copy of the system that this restore did not record and that is not pinned stays in the boot menu: %s; "
              "remove it with `sudo ostree admin undeploy <its number>` once you are sure it is not needed."
              % (indent, ", ".join(found)))


def say_if_booted_copy(ctx: Context, progress: Progress) -> None:
    """The booted deployment is the copy of A0: say what it is and that the command goes on from the recorded step."""
    copy = (progress.state.get(KEY) or {}).get("copy")
    if copy and any(d.get("id") == copy and d.get("booted") for d in deployments(ctx)):
        print("This is the copy of the system from before the restore, not the restored system. This command continues "
              "the restore from the last recorded step.")


def remind(ctx: Context, progress: Progress) -> None:
    """Before each restart the restore asks for: the lines of return with the number of the entry as it is now,
    for a system that may not start again."""
    if ctx.runner.dry_run or not (progress.state.get(KEY) or {}).get("copy"):
        return
    print("Keep these lines where you can read them without this computer (a photo is enough).")
    for line in return_lines(ctx, progress):
        print(line)


def expect_next(ctx: Context, progress: Progress) -> None:
    """Before the last reboot: the deployment that should boot, the first of the list."""
    if progress.state.get(KEY) and not ctx.runner.dry_run:
        progress.state[KEY]["expected"] = deployments(ctx)[0].get("id")
        progress.save()


def _home(ctx: Context) -> Dict[str, Any]:
    entry = next((f for f in (line.split(":") for line in (ctx.host.read_text("/etc/passwd") or "").splitlines())
                  if len(f) >= 7 and f[0] == ctx.cfg.user), None)
    if entry is None:
        return {"name": "home", "passed": False, "detail": "the user %s is not in /etc/passwd" % ctx.cfg.user}
    path = "/var" + entry[5] if entry[5].startswith("/home/") else entry[5]
    try:
        found = os.stat(ctx.host.path(path))
        ok = stat.S_ISDIR(found.st_mode) and found.st_uid == int(entry[2])
    except OSError:
        ok = False
    return {"name": "home", "passed": ok, "detail": "%s is %s" % (path, "the user's" if ok else "missing or not the user's")}


def checks(ctx: Context, progress: Progress) -> List[Dict[str, Any]]:
    """The checks accepted by the user (ADR-0108); `passed` None: it cannot be said."""
    active = {unit: ctx.runner.run(["systemctl", "is-active", unit], check=False).stdout.strip()
              for unit in ("graphical.target", "display-manager.service")}
    down = ["%s is %s" % (u, s or "unknown") for u, s in active.items() if s != "active"]
    out = [{"name": "graphical login", "passed": not down, "detail": "; ".join(down) or "reached"}]
    before = (progress.state.get(KEY) or {}).get("failed_before")
    new = None if before is None else sorted(set(failed_units(ctx)) - set(before))
    out.append({"name": "failed units", "passed": None if new is None else not new,
                "detail": "not known: nothing was recorded before the restore" if new is None
                else "new since before the restore: %s" % ", ".join(new) if new else "none new"})
    out.append(_home(ctx))
    return out


def outcome(ctx: Context, progress: Progress) -> None:
    """C6: which deployment booted, the checks, and the way back; the same in `outcome.json` (ADR-0108)."""
    state = progress.state.get(KEY) or {}
    booted = next((d.get("id") for d in deployments(ctx) if d.get("booted")), None)
    expected = state.get("expected")
    found = checks(ctx, progress)
    print("Outcome (C6):")
    if booted == state.get("copy"):
        print("  booted: the copy of before the restore, not the restored system")
    elif expected and booted != expected:
        print("  booted: %s, but %s was expected: the system was rolled back or another entry was taken" % (booted, expected))
    else:
        print("  booted: %s" % booted)
    for c in found:
        print("  %s: %s, %s" % (c["name"], {True: "ok", False: "NOT OK", None: "not checked"}[c["passed"]], c["detail"]))
    print("  " + NOT_CHECKED)
    say_unrecorded_copies(ctx, progress, "  ")
    if state.get("copy"):
        for line in return_lines(ctx, progress):
            print("  " + line)
        print("  The copy stays until you unpin it: sudo ostree admin pin --unpin %s" % _find(ctx, state["copy"]))
    if ctx.runner.dry_run:
        return
    atomic_write(ctx.host.path("%s/%s" % (progress.directory, OUTCOME)),
                 store.dumps({"format": 1, "time": stored_time(ctx.now()), "booted": booted, "expected": expected,
                              "copy": state.get("copy"), "checks": found}), 0o600)
