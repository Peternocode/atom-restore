#!/usr/bin/env bash
# A Flatpak repository on the machine itself, and its remote (spec E.20): the VM tests install a Flatpak without the
# network (E.15). The application is built here from this script, on a runtime the machine already has, so nothing is
# downloaded; the application is `org.smartsnap.Hello`, the remote `smartsnap-test`.
#
#   REPO=/var/lib/smartsnap-flatpak-repo bash local-flatpak.sh [--system|--user]
#
# Run again on the same machine it builds the same application anew (another commit, the same ref). Run on the target
# of T-full it gives the restored list of Flatpaks a configured remote, as Flathub is on a real system.
set -euo pipefail
installation="${1:---system}"
repo="${REPO:?REPO is the directory of the repository}"
runtime="$(flatpak list "$installation" --runtime --columns=ref | grep -m1 '^org\.kde\.Platform/' || true)"
[ -n "$runtime" ] || { echo "local-flatpak: no org.kde.Platform runtime installed ($installation)" >&2; exit 1; }
build="$(mktemp -d)"
trap 'rm -rf "$build"' EXIT
install -D -m 0755 /dev/stdin "$build/files/bin/hello" <<<'#!/bin/sh
echo hello from smartsnap-test'
mkdir -p "$build/export"
cat >"$build/metadata" <<EOF
[Application]
name=org.smartsnap.Hello
runtime=$runtime
command=hello
EOF
flatpak build-export "$repo" "$build" >/dev/null
flatpak remote-add "$installation" --if-not-exists --no-gpg-verify smartsnap-test "file://$repo"
