#!/usr/bin/env bash
# Static checks of the sources (spec E.15). Development only: nothing here is needed to build or run atom-restore.
#
#   tools/lint.sh            run the checks that must pass, then print the size and complexity report
#   tools/lint.sh --report   only the report
#
# The tools live in a virtual environment (default ~/.venvs/smartsnap-dev; set DEV_VENV to change it),
# declared in pyproject.toml ([dependency-groups], how to make it is there).
set -u

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
venv="${DEV_VENV:-$HOME/.venvs/smartsnap-dev}"
bin="$venv/bin"
cd "$root" || exit 1

for tool in ruff pylint radon shellcheck vermin; do
    if [ ! -x "$bin/$tool" ]; then
        echo "lint: $tool is not installed in $venv (see the header of this script)" >&2
        exit 3
    fi
done

failed=0
step() { printf '\n== %s\n' "$1"; }

if [ "${1:-}" != "--report" ]; then
    step "ruff: mistakes (pyproject.toml)"
    "$bin/ruff" check || failed=1

    step "pylint: duplicated code, 5 lines or more (imports and signatures ignored)"
    "$bin/pylint" --disable=all --enable=duplicate-code --min-similarity-lines=5 \
        --ignore-imports=y --ignore-signatures=y --score=n src/smartsnap tests tools vmtests || failed=1

    step "vermin: the program against the minimum Python of spec/data/languages.json, standard library included (ADR-0092)"
    minimum="$(python3 -c 'import json; print({r["name"]: r for r in json.load(open("spec/data/languages.json"))["languages"]}["python3"]["minimum"])')"
    "$bin/vermin" -q --no-tips --violations -t="$minimum-" src/smartsnap || failed=1

    step "shellcheck: shell scripts, the git hooks and the scripts of the VM tests"
    "$bin/shellcheck" tools/*.sh tools/hooks/* vmtests/*.sh tests/fixtures/disk-format-*/atom-restore/*.sh || failed=1
fi

step "report: size (source lines of code per module)"
"$bin/radon" raw src/smartsnap -j | python3 -c '
import json, sys
rows = sorted(((v["sloc"], k.split("/")[-1]) for k, v in json.load(sys.stdin).items()), reverse=True)
for sloc, name in rows[:8]:
    print("%5d  %s" % (sloc, name))
print("%5d  total of %d modules" % (sum(r[0] for r in rows), len(rows)))'

step "report: complexity, functions of grade C or worse (the limit to watch is D)"
"$bin/radon" cc src/smartsnap -n C -s | grep -vE "^$|blocks"

step "report: maintainability index below A"
"$bin/radon" mi src/smartsnap -n B -s

step "report: the development zone (tools, vmtests, tests): complexity of grade D or worse, maintainability below A"
"$bin/radon" cc tools vmtests tests -n D -s | grep -vE "^$|blocks"
"$bin/radon" mi tools vmtests tests -n B -s

if [ "$failed" -ne 0 ]; then
    printf '\nlint: FAILED\n' >&2
    exit 1
fi
printf '\nlint: the checks passed\n'
