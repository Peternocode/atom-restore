"""T-diff (spec 9.2, E.20, ADR-0043, ADR-0088): the independent check of the list of differences.

Three manifests of each tree (`home`, `var`, `/etc`), all made by the recipe the person runs
(`smartsnap/manifest.sh`, standard tools only): S of the source as it was sent, F of the fresh target before the
restore, R of the target after it. Nothing here imports smartsnap: the list is read as data, the claim under test.

Every attribute in which R differs from S is explained, or it is a line of the result:
- by a rule of the list whose path and condition hold: a rule says "not transferred", so R is then anything but
  the backup's (the fresh F, or what the running system and the restore's own steps made of it);
- or by a row of the noise (`noise.json`): what a booted system changes by itself, each row narrow and with its
  reason, never written from an observed difference (ADR-0043).
And a rule is held to its word: where it holds and the backup's entry differed from the fresh one, R is not the
backup's.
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
    the noise names a directory and what is below it; one of `etc` is matched as it is (E.23)."""
    if rule_tree(rule) != tree:
        return False
    if rule.get("unless") and conditions.get(rule["unless"]):
        return False
    when = rule.get("when")
    if when and not conditions.get("when", {}).get(when, lambda p: False)(path):
        return False
    below = rule["what"] != "etc"
    return any(_matches(p, path, below) for p in rule["paths"])


def check(trees, rules, noise, conditions):
    """The lines of T-diff: (tree, path, attributes, what is wrong), sorted; empty when the list and the noise
    explain every difference. `trees` is {tree: (S, F, R)} of parsed manifests; `conditions` holds `same machine`
    and, under `when`, a test of a path of `/etc` for each condition of the list. A rule says "not transferred":
    where it holds, R may be anything but the backup's entry (the fresh one, or what the running system and the
    restore's own steps made of it since)."""
    lines = []
    for tree, (s, f, r) in sorted(trees.items()):
        for path in sorted(set(s) | set(r)):
            diff = differing(s.get(path), r.get(path))
            held = [x for x in rules if applies(x, tree, path, conditions)]
            if not diff:
                if held and differing(s.get(path), f.get(path)) and all(x["what"] != "subvolume" for x in held):
                    lines.append((tree, path, (), "the backup's came, but rule %r keeps this system's" % held[0]["name"]))
                continue
            wanted = {COVERS[d] for d in diff}
            if any(wanted <= set(x["attributes"]) for x in held):
                continue
            if not any(applies(x, tree, path, conditions) and wanted <= set(x["attributes"]) for x in noise):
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
