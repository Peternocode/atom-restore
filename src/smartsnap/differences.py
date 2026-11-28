"""The list of differences: the rules by which a restored system differs from the one backed up (spec E.23, 10.5).

The list is the rules, not every case (ADR-0057): what the program does not transfer on purpose, what the person
excluded, and the nested subvolumes that no snapshot holds. `send` writes it into the bundle as `differences.json`
(E.2); a restore shows the whole difference it finds, each line under the rule that explains it. The rules of the
program are the one table below, which `tests/test_differences.py` compares with the table of E.23.
"""
from __future__ import annotations

import fnmatch
import json
from typing import Any, Dict, Iterable, List, NamedTuple, Optional, Tuple

from .config import Config
from .errors import Failure
from .render import UDEV_RULE_PATH
from .snapshots import SUBVOLUME_MOUNTS, resolve_path

ETC, VAR, KARGS, SUBVOLUME = "etc", "var", "kargs", "subvolume"
PROGRAM, USER, SYSTEM = "program", "user", "system"
NOT_TRANSFERRED = "not transferred"
SAME_MACHINE = "same machine"  # the rule does not hold on the same machine (`restore_var.same_machine`, ADR-0061)
BOTH_DIFFS = "both systems changed it"  # the condition of a rule decided from the two config-diffs (ADR-0065)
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
SMARTSNAP_KEYS = "smartsnap/keys"  # the key files of the backup disks: not even in etc.tar (capture, 5.4)
ETC_RULES: Tuple[Rule, ...] = (
    Rule(ETC, "accounts", ACCOUNT_FILES + tuple(a + "-" for a in ACCOUNT_FILES) + (".pwd.lock",),
         "merged by name, not copied: the image's accounts keep the numbers of this system"),
    Rule(ETC, "install- or machine-bound",
         ("fstab", "crypttab", "resolv.conf", "mtab", "adjtime", "nvme/hostid",
          "nvme/hostnqn", "sysconfig/anaconda", ".updated", ".rpm-ostree-shadow-mode-fixed*.stamp", ".fedora-kinoite-*",
          SMARTSNAP_KEYS, SMARTSNAP_KEYS + "/*"),
         "they name this installation or its hardware, or the system generates them"),
    Rule(ETC, "image bookkeeping", ("bazzite", "bazzite/*"), "restored, they would misreport the installed image"),
    Rule(ETC, "policy store", ("selinux/targeted", "selinux/targeted/*"), "the compiled SELinux policy of the image"),
    Rule(ETC, "runtime state tied to numeric ids", ("systemd/system.control", "systemd/system.control/*"),
         "runtime state of systemd that names numeric ids"),
    # written by `install` in step C4 with the binary they start and the new key; config.toml is the person's (7.6)
    Rule(ETC, "smartsnap's own generated files",
         ("smartsnap/*.conf", "systemd/system/smartsnap-*", "systemd/system/*/smartsnap-*",
          UDEV_RULE_PATH[len("/etc/"):], "xdg/autostart/smartsnap-restore.desktop"),
         "step C4 writes them again, with the binary they start and the new key"),
    Rule(ETC, "compiled from the image", ("udev/hwdb.bin", "dconf/db/distro"),
         "compiled from files of the image; the new image's own is the current one"),
    Rule(ETC, "the subscriptions of the print server", ("cups/subscriptions.conf", "cups/subscriptions.conf.O"),
         "the print server writes them for the sessions of this installation"),
    Rule(ETC, "the identity of the computer", ("machine-id", "hostname", "ssh/ssh_host_*"),
         "they name this computer to the journal, the network and ssh clients", SAME_MACHINE),
    Rule(ETC, "written by both systems", ("*",),
         "the new system wrote its own; the person can take the backup's", when=BOTH_DIFFS),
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
    """(subvolume, path inside it) of every exclusion of config.toml that lies in a backed-up subvolume."""
    found = set()
    for exclude in cfg.excludes:
        try:
            subvolume, inside, _ = resolve_path(exclude.path)
        except Failure:  # an exclusion outside home and var names no subvolume of the backup
            continue
        found.add((subvolume, inside))
    return found


def rows(cfg: Config, subvolumes: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The rows of `differences.json` (E.23): the rules of the program, then one row per nested subvolume of
    `subvolumes.json`, the person's when config.toml excludes it."""
    out = [_row(r.what, r.name, r.patterns, PROGRAM, r.reason, unless=r.unless, when=r.when,
                **({"attributes": ["value"]} if r.what == KARGS else {})) for r in PROGRAM_RULES]
    mounts = dict(SUBVOLUME_MOUNTS)
    excluded = _excluded(cfg)
    for sv in subvolumes:
        mine = (sv["subvolume"], sv["path"]) in excluded
        absolute = "%s/%s" % (mounts.get(sv["subvolume"], "/" + sv["subvolume"]), sv["path"])
        out.append(_row(SUBVOLUME, absolute, [sv["path"]], USER if mine else SYSTEM,
                        USER_REASON if mine else SYSTEM_REASON, subvolume=sv["subvolume"]))
    return out


def differences_json(cfg: Config, subvolumes: List[Dict[str, Any]]) -> bytes:
    return (json.dumps({"rules": rows(cfg, subvolumes)}, indent=2, sort_keys=True) + "\n").encode()
