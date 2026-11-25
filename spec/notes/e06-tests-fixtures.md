### E.6 Tests and fixtures

- Run: `python3 -m unittest discover -s tests -v` (no root, standard library only). 98 tests at the end of M1, 238 after the exclusion safeguards, 264 after the code layout of E.10, 271 after the flatpak and exclusion fixes below, 334 with `install` (E.11), 396 with `notify` and `check` (E.13), 449 with `disk` (E.14), 460 after the test layout of E.15, 525 with `send` (E.16), 595 with `list`, `restore path` and `status` (E.17): parsers, runner, configuration, preflight, capture, bundle writing, command line, lock, layout and build.
- Recorded fixtures (real output, 2026-11-15): `rpm-ostree-status.json`, `rpm-ostree-kargs.txt`, `flatpak-*.txt`, `lsblk.json`, `findmnt-btrfs.json`, `fstab`, the four account files, `bluetoothctl-list.txt`. `btrfs-subvolume-list.txt` and `ostree-config-diff.txt` were recorded on 2026-11-15 as well (in the second, one Wi-Fi profile name is replaced by `HomeWifi`). Synthetic fixtures in the documented format: `lsattr-*.txt`, and `btrfs-subvolume-list-nested.txt` (a layout with nested subvolumes, used by the nested-subvolume tests; stays synthetic because the real layout has none). See `tests/fixtures/README.md`. The recorded fixtures contain real UUIDs and volume serials of the development machine: keep the repository private.
- Recorded on a fresh Fedora Kinoite in the VM (M9, 2026-11-26): `kinoite-*`, the same commands as the `fresh-*` files of the Bazzite base image; see `tests/fixtures/README.md`.
- **Recording again** (M7, 2026-11-24). A recorded output stays the expected value until the program it comes from
  changes its format, which nothing in the tests can notice. It is recorded again, into a scratch directory first and
  compared with the one in `tests/fixtures/`, when the major version of the image changes (Bazzite 44 to 45: new
  `rpm-ostree`, `btrfs-progs`, `util-linux`), when a parser fails on the host, and before a level-3 drill. A changed
  format gets the new file next to the old one (both parsed by a test), not an edited old one: a machine that has not
  updated still produces it. The commands that need root are run by the user.
- Recorded by the user on 2026-11-15 and checked: a real `capture` run (15 files, 0 warnings), `config-diff` and `subvolume list`. A test bundle written under `/tmp` contains `/etc/shadow` and must be removed afterwards.

