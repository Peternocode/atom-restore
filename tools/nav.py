#!/usr/bin/env python3
"""How the agent read the spec, from the transcripts of Claude Code (development only, standard library only; spec
10.6, ADR-0044). The baseline and the later measurements of the experiments on the spec come from here.

    tools/nav.py report [--dir DIR] [--json]

DIR is the directory of the transcripts of this project, `~/.claude/projects/<the path of the project, every
character that is not a letter or a digit as "-">/`; one `*.jsonl` file is one session. Per session:

    spec reads       tool calls that read a file of `spec/` (Read, or cat, sed -n, grep, head, tail in Bash)
    by Read          how many of them used the Read tool (H8: only those are seen by a hook on Read)
    before change    characters of spec text returned before the first change of the session (H1)
    whole files      reads of a whole file of `spec/` (Read without offset, cat)
    edited modules   modules of `src/smartsnap/` changed in the session
    without note     those of them changed before the session read their note (H6): the note of a module is the
                     row of the table of notes in `spec/README.md` that names it. Not counted for a session that read
                     the spec as one file (`smartsnap-spec.md`, before 2026-11-24), when notes had no files

What is a change and what is a read is recognised from the command, so the numbers are close, not exact: a write
done by a script that names its file only in a variable is not seen.
"""
import glob
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
README = os.path.join(ROOT, "spec", "README.md")
SPEC_FILE = re.compile(r"spec/[\w./-]+\.md|smartsnap-spec\.md")
MONOLITH = "smartsnap-spec.md"  # the spec before it was split into spec/ (2026-11-24): no notes of their own then
MODULE_FILE = re.compile(r"src/smartsnap/(\w+)\.py")
READ_COMMAND = re.compile(r"(^|[;&|(]\s*|\bcd [^;&]*&&\s*)(cat|sed -n|grep|head|tail|awk|less)\b")
# A change of the project: an edit in place, a file opened for writing, a redirection to a path that is not under
# /dev, /tmp or the home directory (scratch files are not changes), a commit.
WRITE_COMMAND = re.compile(r"sed -i|open\([^)]*['\"][wa]['\"]|\.write_text\(|(?<![0-9&])>>?\s*(?!/dev/|/tmp/|~|\$)[\w./-]+"
                           r"|\btee\s+(?!/dev/|/tmp/)|git commit")
WRITE_TOOLS = {"Edit", "Write", "NotebookEdit", "MultiEdit"}


def default_dir(root=ROOT):
    return os.path.join(os.path.expanduser("~/.claude/projects"), re.sub(r"[^A-Za-z0-9]", "-", root))


def module_notes(readme_text):
    """{module: the path of its note under spec/} from the table of notes of spec/README.md."""
    notes = {}
    for line in readme_text.splitlines():
        m = re.match(r"\| `(e\d+-[\w-]+\.md)` \| [^|]+ \| ([^|]+) \|", line)
        if m:
            for module in re.findall(r"`(\w+)`", m.group(2)):
                notes.setdefault(module, "spec/notes/" + m.group(1))
    return notes


def _text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(b.get("text", "") for b in content if isinstance(b, dict))
    return ""


def events(lines):
    """(tool name, input, result text) of every tool call of one transcript, in order."""
    calls, results = [], {}
    for line in lines:
        try:
            record = json.loads(line)
        except ValueError:
            continue
        content = (record.get("message") or {}).get("content") if isinstance(record, dict) else None
        if not isinstance(content, list):
            continue
        for block in content:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use":
                calls.append((block.get("id"), block.get("name"), block.get("input") or {}))
            elif block.get("type") == "tool_result":
                results[block.get("tool_use_id")] = _text(block.get("content"))
    return [(name, inp, results.get(cid, "")) for cid, name, inp in calls]


def _relative(path):
    path = path.replace("\\", "/")
    if path.endswith("/" + MONOLITH):
        return MONOLITH
    for marker in ("/spec/", "/src/smartsnap/"):
        if marker in path:
            return marker[1:] + path.split(marker, 1)[1]
    return path


def _in_project(path):
    """A path of the project, not a scratch file: relative, or under the project (or the path it is reached by)."""
    return not os.path.isabs(path) or any(path.startswith(r + "/") for r in (ROOT, os.path.realpath(ROOT),
                                                                            os.path.expanduser("~/Projects")))


def classify(name, inp):
    """(spec files read, whole-file read, spec read by the Read tool, modules changed, is a change)."""
    if name == "Read":
        path = _relative(inp.get("file_path", ""))
        spec = [path] if SPEC_FILE.fullmatch(path) else []
        return spec, bool(spec) and "offset" not in inp, bool(spec), [], False
    if name in WRITE_TOOLS:
        path = inp.get("file_path", "")
        m = MODULE_FILE.fullmatch(_relative(path))
        return [], False, False, [m.group(1)] if m else [], _in_project(path)
    if name != "Bash":
        return [], False, False, [], False
    cmd = inp.get("command", "")
    writes = bool(WRITE_COMMAND.search(cmd))
    spec = sorted(set(SPEC_FILE.findall(cmd))) if READ_COMMAND.search(cmd) and not writes else []
    whole = bool(spec) and re.search(r"(^|&&\s*)cat\s", cmd) is not None and "|" not in cmd
    modules = sorted(set(MODULE_FILE.findall(cmd))) if writes else []
    return spec, whole, False, modules, writes


def session(lines, notes):
    out = {"tools": 0, "spec_reads": 0, "by_read": 0, "before_change": 0, "whole_files": 0,
           "edited_modules": [], "without_note": [], "monolith": False}
    read_so_far, changed = set(), False
    for name, inp, result in events(lines):
        out["tools"] += 1
        spec, whole, by_read, modules, change = classify(name, inp)
        if spec:
            out["spec_reads"] += 1
            out["by_read"] += by_read
            out["whole_files"] += whole
            read_so_far.update(spec)
            out["monolith"] = out["monolith"] or MONOLITH in spec
            if not changed:
                out["before_change"] += len(result)
        for module in modules:
            if module not in out["edited_modules"]:
                out["edited_modules"].append(module)
                if notes.get(module) and notes[module] not in read_so_far:
                    out["without_note"].append(module)
        changed = changed or change
    if out["monolith"]:
        out["without_note"] = None  # the notes were sections of one file then; H6 does not apply
    return out


def report(directory, as_json=False, readme=README):
    with open(readme, encoding="utf-8") as fh:
        notes = module_notes(fh.read())
    rows = []
    for path in sorted(glob.glob(os.path.join(directory, "*.jsonl")), key=os.path.getmtime):
        with open(path, encoding="utf-8", errors="replace") as fh:
            row = session(fh, notes)
        row["session"] = os.path.basename(path)[:8]
        rows.append(row)
    if as_json:
        print(json.dumps(rows, indent=2))
        return 0
    print("%-8s %6s %10s %8s %14s %11s  %s" % ("SESSION", "TOOLS", "SPEC READS", "BY READ", "BEFORE CHANGE",
                                              "WHOLE FILES", "EDITED MODULES WITHOUT THEIR NOTE"))
    for r in rows:
        note = ("(one spec file then)" if r["without_note"] is None else
                "%d of %d %s" % (len(r["without_note"]), len(r["edited_modules"]), " ".join(r["without_note"])))
        print("%-8s %6d %10d %8d %14d %11d  %s" % (r["session"], r["tools"], r["spec_reads"], r["by_read"],
                                                  r["before_change"], r["whole_files"], note))
    return 0


def main(argv):
    if argv[:1] != ["report"]:
        print(__doc__, file=sys.stderr)
        return 2
    directory = argv[argv.index("--dir") + 1] if "--dir" in argv else default_dir()
    return report(directory, "--json" in argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
