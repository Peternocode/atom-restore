"""T-diff (spec 9.2, E.20, ADR-0043, ADR-0088): the independent check of the list of differences.

Three manifests of each tree (`home`, `var`, `/etc`), all made by the recipe the person runs
(`atom-restore/manifest.sh`, standard tools only): S of the source as it was sent, F of the fresh target before the
restore, R of the target after it. Nothing here imports atom-restore: the list is read as data, the claim under test.

Every attribute in which R differs from S is explained, or it is a line of the result (7.8 names the same three
kinds of explanation for the restore's own report):
- by a rule of the list whose path and condition hold: a rule says "not transferred", so R is then anything but
  the backup's (the fresh F, or what the running system and the restore's own steps made of it). The rules with
  `unless` come first: where the identity of the backup is kept, their paths are taken, and no other rule of the
  list holds for them (7.4, 7.6, ADR-0065);
- by a step of the restore that the spec describes (`STEPS`, each with its section): what the restore itself does
  to an entry after it took it; a relabel by the policy (`RELABEL`) explains a label that is the policy's;
- or by a row of the noise (`noise.json`): what a booted system changes by itself, each row narrow and with its
  reason, never written from an observed difference (ADR-0043).
And a rule is held to its word: where it holds and the backup's entry differed from the fresh one, R is not the
backup's, unless a step of the restore made it so.
"""
import fnmatch
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
NOISE = os.path.join(HERE, "noise.json")
TREES = ("home", "var", "etc")
# What the list's attributes cover of the manifest's: presence and type are content (an entry that is not there
# or is another kind of file has another content).
COVERS = {"presence": "content", "type": "content", "content": "content", "mode": "mode", "owner": "owner",
          "xattrs": "xattrs"}
# What the restore does to an entry after it took it, as the spec describes it: each row narrow, by attribute, with
# the section that describes the step. Not a row of the noise (a booted system does not do it by itself) and not a
# rule of the list (the entry is the backup's, then the step changes it).
STEPS = [
    {"what": "etc", "step": "B6", "below": True,
     "paths": ["selinux/targeted/active", "selinux/targeted/contexts/files/file_contexts.local",
               "selinux/targeted/contexts/files/file_contexts.local.bin"],
     "attributes": ["content", "mode", "owner", "xattrs"],
     "reason": "7.6, the local changes of SELinux (ADR-0064 point 10): B6 gives the backup's lines to "
               "`semanage import`, which rebuilds the policy store with them"},
    {"what": "var", "step": "C5", "paths": ["lib/containers/storage/db.sql", "lib/containers/storage/storage.lock"],
     "attributes": ["content"],
     "reason": "7.7, C5: the report runs `podman ps -a`, which opens the storage of podman and writes its database "
               "and lock (by reasoning: the noise of two boots does not touch them)"},
]

# The steps that relabel a whole tree by the policy's file contexts, as a full relabel (`/.autorelabel`) does: a label
# a program set when it created the file (a type transition of the policy) or one an entry kept from another place
# gives way to the type `matchpathcon` names for its path. They explain a difference of the label alone, and only
# where the restored type is the policy's (the VM is asked, `conditions["policy label"]`; without `-F` restorecon
# sets the type only, so the user of the context stays).
RELABEL = {
    "var": ("C1", "7.7, C1: `restorecon -R -x /var` gives the backup's var the labels of the policy"),
    "etc": ("B6", "7.6: `restorecon -R /etc` after B6 gives /etc the labels of the policy"),
}
LABEL = "security.selinux="


def label(entry):
    """The SELinux context of an entry of a manifest, or None."""
    for x in (entry or {}).get("xattrs", ()):
        if x.startswith(LABEL):
            return x[len(LABEL):].strip('"')
    return None


def label_only(a, b):
    """Whether entries a and b differ in their SELinux label and in nothing else."""
    if a is None or b is None or differing(a, b) != ["xattrs"]:
        return False
    rest = lambda e: tuple(x for x in e["xattrs"] if not x.startswith(LABEL))  # noqa: E731
    return rest(a) == rest(b)


# Every step of the tables of 7.3, 7.4 and 7.7, and what it does to the trees T-diff compares: a row of `STEPS`
# (`steps:`), or why no row is needed, or the open question (`open:`). A step the spec adds and this table lacks fails
# `tests/test_tdiff.py`, so that T-diff is thought over for it before a run shows its effect as "not explained".
RESTORE_STEPS = {
    "A1": "chooses the backup; writes nothing to the trees",
    "A2": "compares the image's name; writes nothing",
    "A3": "a rebase: the image (a fact of T-diff); ostree merges /etc into the new deployment as at an update (3.2), "
          "before B6 takes anything",
    "A4": "layers packages: the image, not the trees",
    "A5": "kernel arguments: a fact of T-diff (`/proc/cmdline`)",
    "A6": "a reboot: the noise of a boot",
    "B1": "receives the snapshot of home below the snapshot directory, outside the trees",
    "B2": "a writable snapshot of the backup's home: S itself",
    "B3": "checks an owner; writes nothing",
    "B4": "recreates the subvolumes the person excluded: the rows `subvolume` of the list",
    "B5": "puts the backup's home in place: S",
    "B6": "steps: the identity, the accounts (rule `accounts`) and the files of /etc (the rules of `etc`) are the list; "
          "`semanage import` is a row of STEPS; `restorecon -R /etc` is in RELABEL (ADR-0089)",
    "B7": "puts the backup's var in place but the rules of `var` and `--var-keep`: the list",
    "B8": "checks fstab; writes nothing",
    "B9": "a reboot: the noise of a boot",
    "C1": "steps: `restorecon -R -x /var` is in RELABEL (ADR-0089)",
    "C2": "installs into lib/flatpak what the backup's list lacks, nothing when the backup's lib/flatpak came (the "
          "case of test_restore); a scenario that installs needs a row",
    "C3": "deferred; does nothing",
    "C4": "printed, not run; R is made before it",
    "C5": "steps: the report runs `podman ps -a`, a row of STEPS",
}


def _path(raw):
    return "" if raw == "." else raw[2:] if raw.startswith("./") else raw


def parse(text):
    """{path: {"type", "mode", "owner", "content", "xattrs"}} of a manifest of the recipe."""
    entries, part, current, pending = {}, None, None, ""
    for line in text.split("\n"):
        if line.startswith("## "):
            part = line[3:].split(":", 1)[0].split(" ", 1)[0]
            continue
        if not line and part != "xattrs":
            continue
        if part == "entries":
            fields = line.rsplit(" ", 4)
            if len(fields) < 5:  # a name with a newline: `find -printf` writes it as it is
                pending += line + "\n"
                continue
            path, kind, mode, owner, group = fields
            path, pending = pending + path, ""
            entries[_path(path)] = {"type": kind, "mode": mode, "owner": owner + ":" + group, "content": None,
                                    "xattrs": ()}
        elif part == "links":
            path, target = line.split(" -> ", 1)
            entries[_path(path)]["content"] = target
        elif part == "sha256":
            digest, path = line.split("  ", 1)
            if digest.startswith("\\"):  # sha256sum escapes a name with a backslash or a newline
                digest, path = digest[1:], path.replace("\\n", "\n").replace("\\\\", "\\")
            entries[_path(path)]["content"] = digest
        elif part == "xattrs":
            if line.startswith("# file: "):
                current = _path(line[len("# file: "):])
            elif line and current in entries:
                entries[current]["xattrs"] += (line,)
    return entries


def differing(a, b):
    """The attributes in which entry b differs from entry a (None: not there)."""
    if a is None or b is None:
        return [] if a is b else ["presence"]
    return [k for k in ("type", "mode", "owner", "content", "xattrs") if a[k] != b[k]]


def _matches(pattern, path, below):
    return fnmatch.fnmatchcase(path, pattern) or (below and path.startswith(pattern.rstrip("/") + "/"))


def rule_tree(rule):
    if rule["what"] == "subvolume":
        return rule.get("subvolume") or ("home" if rule["name"].startswith("/var/home/") else "var")
    return rule["what"]


def applies(rule, tree, path, conditions):
    """Whether `rule` (of the list or of the noise) holds for `path` of `tree`. A pattern of `var`, `subvolume` and
    the noise names a directory and what is below it; one of `etc` is matched as it is (E.23), unless the row says
    `below` (a step of the restore that rebuilds a directory)."""
    if rule_tree(rule) != tree:
        return False
    if rule.get("unless") and conditions.get(rule["unless"]):
        return False
    when = rule.get("when")
    if when and not conditions.get("when", {}).get(when, lambda p: False)(path):
        return False
    below = rule.get("below", rule["what"] != "etc")
    return any(_matches(p, path, below) for p in rule["paths"])


def _identity_kept(rules, tree, path, conditions):
    """Whether a rule with `unless` names `path` and its condition holds: the identity of the backup is kept, so the
    entry is taken, whatever else the list says of it (7.4, 7.6, ADR-0065)."""
    return any(rule_tree(x) == tree and x.get("unless") and conditions.get(x["unless"])
               and any(_matches(p, path, x["what"] != "etc") for p in x["paths"]) for x in rules)


def _explained(rows, tree, path, wanted, conditions):
    return any(applies(x, tree, path, conditions) and wanted <= set(x["attributes"]) for x in rows)


def _type(context):
    parts = (context or "").split(":")
    return parts[2] if len(parts) > 2 else None


def _relabelled(tree, path, s, r, conditions, relabel):
    """`restorecon` without `-F` sets the type of a context and leaves its user, role and level (restorecon(8)), so
    the type is what is compared with the policy's."""
    policy = _type(conditions.get("policy label", {}).get((tree, path)))
    return tree in relabel and label_only(s, r) and policy is not None and policy == _type(label(r))


def _appended_to_this_systems(tree, path, f, r):
    """The pool line (7.2) is written by no step of the tables: the restore adds it to this system's `fstab` and
    leaves the old file beside it. Where the source's `fstab` was this one with that line, the result is the source's
    byte for byte, and the old file, equal to the fresh `fstab`, shows that nothing was taken from the backup."""
    return tree == "etc" and path == "fstab" and any(
        name.startswith("fstab.before-restore.") and not differing(f.get(path), e) for name, e in r.items())


def check(trees, rules, noise, conditions, steps=(), relabel=None):
    """The lines of T-diff: (tree, path, attributes, what is wrong), sorted; empty when the list and the noise
    explain every difference. `trees` is {tree: (S, F, R)} of parsed manifests; `conditions` holds `same machine`
    and, under `when`, a test of a path of `/etc` for each condition of the list. A rule says "not transferred":
    where it holds, R may be anything but the backup's entry (the fresh one, or what the running system and the
    restore's own steps made of it since); `steps` are the rows of the restore's own steps (`STEPS`), `relabel` the
    trees a step relabels (`RELABEL`), with the policy's label of a path under `conditions["policy label"]`."""
    lines = []
    for tree, (s, f, r) in sorted(trees.items()):
        for path in sorted(set(s) | set(r)):
            diff = differing(s.get(path), r.get(path))
            held = [] if _identity_kept(rules, tree, path, conditions) else \
                [x for x in rules if applies(x, tree, path, conditions)]
            if not diff:
                if held and differing(s.get(path), f.get(path)) and all(x["what"] != "subvolume" for x in held) \
                        and not any(applies(x, tree, path, conditions) for x in steps) \
                        and not _appended_to_this_systems(tree, path, f, r):
                    lines.append((tree, path, (), "the backup's came, but rule %r keeps this system's" % held[0]["name"]))
                continue
            wanted = {COVERS[d] for d in diff}
            if any(wanted <= set(x["attributes"]) for x in held):
                continue
            if _relabelled(tree, path, s.get(path), r.get(path), conditions, relabel or {}):
                continue
            if not _explained(list(steps) + list(noise), tree, path, wanted, conditions):
                lines.append((tree, path, tuple(diff), "not explained"))
    return lines


def unobserved(trees, rules, conditions):
    """The rules that hold for an entry of the source that the fresh system had otherwise, but saw none: a rule
    of the list is observed, or its case did not arise in the run (spec 10.5 step 5)."""
    seen = set()
    for tree, (s, f, _r) in trees.items():
        for path in set(s) | set(f):
            if differing(s.get(path), f.get(path)):
                for rule in rules:
                    if applies(rule, tree, path, conditions):
                        seen.add(rule["name"])
    return sorted({r["name"] for r in rules} - seen)


def changed_paths(config_diff):
    """The paths of `/etc` that `ostree admin config-diff` names, by its letter (`M`, `A`, `D`)."""
    out = {}
    for line in config_diff.splitlines():
        if line.strip():
            letter, path = line.split(None, 1)
            out[path.strip()] = letter
    return out


def etc_conditions(old_diff, new_diff, s, f):
    """The conditions `when` of the rules of `/etc` (E.23), from the `config-diff` of the source (the bundle's) and
    of the fresh target, and the manifests of both."""
    old, new = changed_paths(old_diff), changed_paths(new_diff)

    def changed(diff, path):
        return any(path == p or path.startswith(p + "/") for p in diff if diff[p] in "AM")
    return {
        "both systems changed it": lambda p: changed(old, p) and changed(new, p) and differing(s.get(p), f.get(p)),
        "the old system did not change it": lambda p: not changed(old, p),
        "only the new system changed it": lambda p: changed(new, p) and not changed(old, p),
    }


def load_noise():
    with open(NOISE) as fh:
        return json.load(fh)["rows"]


def text(lines):
    return "\n".join("%s %s [%s]: %s" % (tree, path or ".", ",".join(attrs), why) for tree, path, attrs, why in lines)
