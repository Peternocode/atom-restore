"""The list of differences: the rules by which a restored system differs from the one backed up (spec E.23, 10.5).

The list is the rules, not every case (ADR-0057): what the program does not transfer on purpose, what the person
excluded, and the nested subvolumes that no snapshot holds. `send` writes it into the bundle as `differences.json`
(E.2); a restore shows the whole difference it finds, each line under the rule that explains it. The rules of the
program are the one table below, which `tests/test_differences.py` compares with the table of E.23.
"""
from __future__ import annotations

import argparse
import fnmatch
import glob
import json
import os
from typing import Any, Dict, Iterable, List, NamedTuple, Optional, Tuple

from . import NAME
from . import bundle as names
from . import store
from .activity import activity
from .config import Config
from .context import Context
from .errors import EXIT_OK, Failure, PreconditionError
from .fstree import allocated
from .render import BUNDLE_DIR, UDEV_RULE_PATH
from .snapshots import SUBVOLUME_MOUNTS, resolve_path
from .text import columns, human_size

ETC, VAR, KARGS, SUBVOLUME = "etc", "var", "kargs", "subvolume"
PROGRAM, USER, SYSTEM = "program", "user", "system"
NOT_TRANSFERRED = "not transferred"
SAME_MACHINE = "same machine"  # the rule does not hold on the same machine (`restore_var.same_machine`, ADR-0061)
BOTH_DIFFS = "both systems changed it"  # the condition of a rule decided from the two config-diffs (ADR-0065)
OLD_UNCHANGED = "the old system did not change it"  # not in the config-diff of the backup (ADR-0062, ADR-0071)
FRESH_ONLY = "only the new system changed it"  # in the config-diff of the new system only (ADR-0071)
ALL_ATTRIBUTES = ("content", "mode", "owner", "xattrs")


class Rule(NamedTuple):
    """A rule of the program: `patterns` are matched against the path relative to /etc (`etc`) or to the subvolume
    `var` (`var`). `unless`: the condition under which the rule does not hold, or None. `when`: a condition the
    restore decides from the structure of both systems (not from the path alone), or None."""
    what: str
    name: str
    patterns: Tuple[str, ...]
    reason: str
    unless: Optional[str] = None
    when: Optional[str] = None


ACCOUNT_FILES = ("passwd", "group", "shadow", "gshadow", "subuid", "subgid")  # merged by B6 (restore_accounts)
ETC_KEY_FILES = f"{NAME}/keys"  # the key files of the backup disks: not even in etc.tar (capture, 5.4)
ETC_RULES: Tuple[Rule, ...] = (
    Rule(ETC, "accounts", ACCOUNT_FILES + tuple(a + "-" for a in ACCOUNT_FILES) + (".pwd.lock",),
         "merged by name, not copied: the image's accounts keep the numbers of this system"),
    Rule(ETC, "install- or machine-bound",
         ("fstab", "crypttab", "resolv.conf", "mtab", "adjtime", "nvme/hostid",
          "nvme/hostnqn", "sysconfig/anaconda", ".updated", ".rpm-ostree-shadow-mode-fixed*.stamp", ".fedora-kinoite-*",
          ETC_KEY_FILES, ETC_KEY_FILES + "/*"),
         "they name this installation or its hardware, or the system generates them"),
    Rule(ETC, "image bookkeeping", ("bazzite", "bazzite/*"), "restored, they would misreport the installed image"),
    Rule(ETC, "policy store", ("selinux/targeted", "selinux/targeted/*"), "the compiled SELinux policy of the image"),
    Rule(ETC, "runtime state tied to numeric ids", ("systemd/system.control", "systemd/system.control/*"),
         "runtime state of systemd that names numeric ids"),
    # written by `install` in step C4 with the binary they start and the new key; config.json comes from the backup (7.6)
    Rule(ETC, f"{NAME}'s own generated files",
         (f"{NAME}/*.conf", f"systemd/system/{NAME}-*", f"systemd/system/*/{NAME}-*",
          UDEV_RULE_PATH[len("/etc/"):], f"xdg/autostart/{NAME}-restore.desktop"),
         "step C4 writes them again, with the binary they start and the new key"),
    Rule(ETC, "compiled from the image", ("udev/hwdb.bin", "dconf/db/distro"),
         "compiled from files of the image; the new image's own is the current one"),
    Rule(ETC, "the subscriptions of the print server", ("cups/subscriptions.conf", "cups/subscriptions.conf.O"),
         "the print server writes them for the sessions of this installation"),
    Rule(ETC, "the identity of the computer", ("machine-id", "hostname", "ssh/ssh_host_*"),
         "they name this computer to the journal, the network and ssh clients", SAME_MACHINE),
    Rule(ETC, "written by both systems", ("*",),
         "the new system wrote its own; the person can take the backup's", when=BOTH_DIFFS),
    Rule(ETC, "the defaults of the image", ("*",),
         "the old system did not change them; the new image brings its own version", when=OLD_UNCHANGED),
    Rule(ETC, "changed by the new system only", ("*",),
         "the restore writes what the old system changed and removes nothing", when=FRESH_ONLY),
)
VAR_RULES: Tuple[Rule, ...] = (
    Rule(VAR, "the state of the image's updater", ("lib/rpm-ostree", "lib/rpm-ostree-countme"),
         "it describes the deployments of this installation"),
    Rule(VAR, "the state of systemd", ("lib/systemd",), "it belongs to this installation"),
    Rule(VAR, "links into the image and /etc", ("lib/rpm", "lib/selinux"),
         "symlinks to /usr/share/rpm and /etc/selinux (3.2)"),
    Rule(VAR, "caches and temporary files", ("cache", "tmp"), "nothing in them is the person's"),
    Rule(VAR, "another subvolume", ("home",), "the mount point of the subvolume home, restored by phase B"),
    Rule(VAR, "the record of the installation", ("log/anaconda", "roothome/anaconda-ks.cfg"),
         "the installer's log and answers of the new installation"),
    Rule(VAR, "the home of the login screen", ("lib/plasmalogin",), "the login screen writes it itself"),
    Rule(VAR, "network leases", ("lib/NetworkManager/*.lease",), "the DHCP server gives new ones"),
    Rule(VAR, "the identity of the network", ("lib/NetworkManager/secret_key",),
         "it derives this computer's stable addresses", SAME_MACHINE),
    Rule(VAR, "the drift of the clock", ("lib/chrony/drift",), "it is measured on this computer's clock", SAME_MACHINE),
    Rule(VAR, "the checksum of authselect", ("lib/authselect",),
         "it checks the files authselect wrote into /etc, which follow the image"),
    Rule(VAR, "the pairings of this computer's hardware", ("lib/bluetooth", "lib/fprint", "lib/boltd"),
         "Bluetooth pairings, fingerprints and Thunderbolt devices belong to its adapters and readers", SAME_MACHINE),
)
KARG_RULES: Tuple[Rule, ...] = (
    Rule(KARGS, "the arguments of this installation",
         ("root", "ostree", "rd.luks.uuid", "rd.luks.name", "rd.luks.options", "rd.lvm.lv", "rd.md.uuid", "resume",
          "BOOT_IMAGE", "initrd"),
         "they name the disks, the deployment and the boot files of this installation"),
)
PROGRAM_RULES: Tuple[Rule, ...] = ETC_RULES + VAR_RULES + KARG_RULES
# The keys of the kernel arguments that A5 never carries over (`key` or `key=value`, compared by key)
INSTALL_BOUND_KARGS = frozenset(p for rule in KARG_RULES for p in rule.patterns)



def holds(rule: Rule, same_machine: bool) -> bool:
    """Whether `rule` applies: always, unless its condition is met (`same machine`: the answer of the identity of
    the computer, ADR-0061)."""
    return not (rule.unless == SAME_MACHINE and same_machine)


def var_never(same_machine: bool) -> Tuple[str, ...]:
    """The paths of `var` that are never taken (7.5): those of the rules that hold, without a wildcard."""
    return tuple(p for rule in VAR_RULES if holds(rule, same_machine) for p in rule.patterns if "*" not in p)


VAR_NEVER: Tuple[str, ...] = var_never(True)  # the rules that hold on every machine

USER_REASON = "excluded by the person (5.7)"
SYSTEM_REASON = "a nested subvolume made by another program; a snapshot does not descend into it (3.1)"


def etc_rule(path: str) -> Optional[Rule]:
    """The rule of /etc that `path` (relative to /etc) falls under by its path alone, or None; a rule with `when` is
    decided by the restore (`restore_etc.decide`)."""
    for rule in ETC_RULES:
        if rule.when is None and any(fnmatch.fnmatchcase(path, p) for p in rule.patterns):
            return rule
    return None


def _row(what: str, name: str, paths: Iterable[str], by: str, reason: str, **extra: Any) -> Dict[str, Any]:
    row = {"what": what, "name": name, "paths": list(paths), "attributes": list(ALL_ATTRIBUTES),
           "kind": NOT_TRANSFERRED, "by": by, "reason": reason, "unless": None, "when": None, "size": None}
    row.update(extra)
    return row


def _excluded(cfg: Config) -> set:
    """(subvolume, path inside it) of every exclusion of config.json that lies in a backed-up subvolume."""
    found = set()
    for exclude in cfg.excludes:
        try:
            subvolume, inside, _ = resolve_path(exclude.path)
        except Failure:  # an exclusion outside home and var names no subvolume of the backup
            continue
        found.add((subvolume, inside))
    return found


Sizes = Dict[Tuple[str, str], int]  # (what, name) of a row: the bytes it holds


def _absolute(sv: Dict[str, Any]) -> str:
    return "%s/%s" % (dict(SUBVOLUME_MOUNTS).get(sv["subvolume"], "/" + sv["subvolume"]), sv["path"])


def measure(ctx: Context, subvolumes: List[Dict[str, Any]]) -> Sizes:
    """The sizes of the rows that can be large (ADR-0070): each rule of `var`, by its patterns in the live `/var`,
    and each nested subvolume, as `du -sx` counts them (`fstree.allocated`). The rules of `/etc` and of the kernel
    arguments are not measured."""
    mounts = dict(SUBVOLUME_MOUNTS)
    var = ctx.host.path(mounts["var"])
    others = {os.path.relpath(m, mounts["var"]) for s, m in mounts.items() if m.startswith(mounts["var"] + "/")}
    sizes: Sizes = {}
    with activity("measuring what a restore does not bring back", "entries") as act:
        for rule in VAR_RULES:
            if set(rule.patterns) <= others:  # the mount point of another subvolume: its size is that subvolume's
                continue
            found = {p for pattern in rule.patterns for p in glob.glob(os.path.join(glob.escape(var), pattern))}
            sizes[(VAR, rule.name)] = sum(allocated(p, act.add) for p in found)
        for sv in subvolumes:
            sizes[(SUBVOLUME, _absolute(sv))] = allocated(ctx.host.path(_absolute(sv)), act.add)
    return sizes


def rows(cfg: Config, subvolumes: List[Dict[str, Any]], sizes: Optional[Sizes] = None) -> List[Dict[str, Any]]:
    """The rows of `differences.json` (E.23): the rules of the program, then one row per nested subvolume of
    `subvolumes.json`, the person's when config.json excludes it; `size` from `sizes` where it was measured."""
    sizes = sizes or {}
    out = [_row(r.what, r.name, r.patterns, PROGRAM, r.reason, unless=r.unless, when=r.when, size=sizes.get((r.what, r.name)),
                **({"attributes": ["value"]} if r.what == KARGS else {})) for r in PROGRAM_RULES]
    excluded = _excluded(cfg)
    for sv in subvolumes:
        mine = (sv["subvolume"], sv["path"]) in excluded
        name = _absolute(sv)
        out.append(_row(SUBVOLUME, name, [sv["path"]], USER if mine else SYSTEM,
                        USER_REASON if mine else SYSTEM_REASON, subvolume=sv["subvolume"], size=sizes.get((SUBVOLUME, name))))
    return out


def differences_json(cfg: Config, subvolumes: List[Dict[str, Any]], sizes: Optional[Sizes] = None) -> bytes:
    return store.dumps({"rules": rows(cfg, subvolumes, sizes)})


# --- shown where only the backup exists (10.5 step 4): the README of the disk, `install`, `differences` ---

GROUPS = (  # the headings of the list as people read it, in this order (ADR-0070)
    ("excluded by you (exclude add)", lambda r: r["what"] == SUBVOLUME and r["by"] == USER),
    ("subvolumes of other programs: a snapshot does not hold them", lambda r: r["what"] == SUBVOLUME and r["by"] != USER),
    ("/var: the new system's own is kept", lambda r: r["what"] == VAR),
    ("/etc: the new system's own is kept", lambda r: r["what"] == ETC),
    ("kernel arguments: the new system's own are kept", lambda r: r["what"] == KARGS),
)
PATHS_SHOWN = 3
CONDITIONS = {SAME_MACHINE: "the backup's if you keep its identity"}
ANY_FILE = {BOTH_DIFFS: "any file that both systems changed", OLD_UNCHANGED: "any file the old system did not change",
            FRESH_ONLY: "any file only the new system changed"}


def _what(row: Dict[str, Any]) -> str:
    if row["what"] == SUBVOLUME:
        return row["name"]
    paths = row["paths"]
    shown = ", ".join(paths[:PATHS_SHOWN]) + (", and %d more" % (len(paths) - PATHS_SHOWN) if len(paths) > PATHS_SHOWN else "")
    condition = CONDITIONS.get(row.get("unless") or "")
    return "%s (%s)%s" % (row["name"], ANY_FILE.get(row.get("when") or "", shown), "; " + condition if condition else "")


def lines(found: List[Dict[str, Any]], reasons: bool = False) -> List[str]:
    """The list as people read it (ADR-0070): a heading per group, a row per line with its size where measured,
    aligned as a table; `reasons` adds the reason of each row under it (the command `differences`)."""
    out: List[str] = []
    for heading, member in GROUPS:
        # the largest first, as dust and `du | sort -h` show them; the rows without a size keep the order of E.23
        group = sorted((r for r in found if member(r)), key=lambda r: -(r.get("size") or 0))
        if not group:
            continue
        out.append(heading + ":")
        sizes = [human_size(r["size"]) if r.get("size") else "" for r in group]
        width = max(len(x) for x in sizes)
        for text, r in zip(columns(list(zip(sizes, (_what(r) for r in group))), "  ", right=(0,)), group):
            out.append(text.replace("  ", "", 1) if not width else text)
            if reasons and r["what"] != SUBVOLUME:
                out.append(" " * (4 + width if width else 4) + r["reason"])
    return out


LAST = os.path.join(BUNDLE_DIR, names.DIFFERENCES)


ROW_TYPES = {"what": str, "name": str, "paths": list, "by": str, "reason": str}


def _row_ok(row: Any) -> bool:
    return (isinstance(row, dict) and all(isinstance(row.get(k), t) for k, t in ROW_TYPES.items())
            and all(isinstance(p, str) for p in row["paths"]) and isinstance(row.get("size"), (int, type(None)))
            and all(isinstance(row.get(k), (str, type(None))) for k in ("unless", "when")))


def read_last(ctx: Context) -> Optional[List[Dict[str, Any]]]:
    """The rows of the last capture (5.4), or None before the first one or when they are not rows of E.23 (a
    damaged file, another version)."""
    try:
        found = json.loads(ctx.host.read_text(LAST) or "null")["rules"]
    except (ValueError, TypeError, KeyError):
        return None
    return found if isinstance(found, list) and all(_row_ok(r) for r in found) else None


def cmd_differences(ctx: Context, args: argparse.Namespace) -> int:
    """The command `differences`: what a restore from the last backup does not bring back, and why (E.23)."""
    found = read_last(ctx)
    if found is None:
        raise PreconditionError(f"%s is missing or unreadable: the list is written by `{NAME} send` (or `savepoint "
                                "create`) before each snapshot" % LAST)
    if args.json:
        print(json.dumps({"rules": found}, indent=2, sort_keys=True))
        return EXIT_OK
    print("What a restore from the last backup does not bring back, and why (sizes as on this system then):")
    for text in lines(found, reasons=True):
        print(text)
    return EXIT_OK
