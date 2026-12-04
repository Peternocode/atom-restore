### E.2 Schemas (bundle format 2)

`manifest.json`:

```json
{"format": 2, "atom-restore_version": "0.1.0-m1", "created": "2026-11-15T10:00:00Z", "hostname": "…",
 "warnings": ["…"],
 "files": {"<name>": {"size": 123, "sha256": "…"}}}
```

`files` lists every other file of the bundle; the manifest itself is not listed. Restore verifies the hashes before use (D7).

`image.json` (booted deployment of `rpm-ostree status --json`):

```json
{"reference": "ostree-image-signed:docker://ghcr.io/ublue-os/bazzite-nvidia-open:stable",
 "digest": "sha256:…", "version": "44.20261012.1", "timestamp": 1791849998, "checksum": "…", "pinned": false,
 "layered_requested": [], "layered_installed": [], "local_packages": [],
 "overrides_replace": [], "overrides_remove": []}
```

`machine.json`:

```json
{"hostname": "…", "sys_vendor": "LENOVO", "board_name": "LNVNB161216", "product_name": "82B5",
 "product_uuid": null, "bluetooth_adapters": ["B4:0E:DE:96:17:65"],
 "user": {"name": "pedro", "uid": 1000, "gid": 1000, "home": "/home/pedro"}}
```

`subvolumes.json`: a list of nested subvolumes inside the configured subvolumes, sorted by subvolume and path; `path` is relative to the containing subvolume; `nocow` comes from `lsattr -d`; `uid`, `gid`, `mode` (integer) are those of the directory.

```json
[{"subvolume": "home", "path": "pedro/.cache", "id": 271, "nocow": false, "uid": 1000, "gid": 1000, "mode": 493}]
```

`differences.json`: E.23.

`usr-etc-sums.json`: `{"<path relative to /etc>": "<sha256 of /usr/etc/<path>>" | "link:<target>"}`, sorted keys, for each `M` entry of `etc-diff.txt` whose default is a file or a symlink (`capture.image_default_sums`); a directory or a missing default is left out. A file of M13 (ADR-0059).

`selinux-local.txt`: the output of `semanage export` as it is, one command per line (`boolean -m -1 virt_use_nfs`, `fcontext -a -f a -t … '/srv/www(/.*)?'`), the `<kind> -D` lines first; absent when SELinux is not enabled or `semanage export` failed (a warning). Read by `parsers.parse_semanage_export`, which leaves the `-D` lines out (7.6). A file of M13 (ADR-0059).

`image_name(reference)` strips the transport and tag (`ghcr.io/ublue-os/bazzite-nvidia-open`); step A2 compares these names.

**Changing a format** (M10, 4.3). What is written to the backup disk is read later by a newer version of the tool,
or by a person without it (E.22), so a change of what is written only adds fields that a reader of the same format
may ignore, or it takes a new format number. A reader refuses a number it does not know (the bundle and the marker
stop with a message; the savepoint labels, which are only a help, are then not shown). Every format of each file is kept
as golden files in `tests/fixtures/disk-format-<n>/` (E.6): the bundle, the marker `.atom-restore-target`, the savepoint
labels and `state.json`; `test_disk_format` fails when this version writes the newest differently or cannot read one of them, and when a golden file changed or was removed after the commit that added it (ADR-0034).
The bundle of M13 was the exception while M13 ran (ADR-0059); format 2 records it (ADR-0087).
A new number records `disk-format-<n>` beside it, and the readers are tested on both. A rename of the program records the golden files again, and they are frozen from that commit on (E.10, ADR-0098). The numbers: one per file (ADR-0087): the bundle
`format` 2 (`bundle.FORMAT`, which `capture` writes), the labels `format` 2 (`snapshots.LABELS_FORMAT`) and `state.json` `format` 2
(`state.STATE_FORMAT`), the marker `format` 1 (`target.MARKER_FORMAT`; its format 2 is the layout of ADR-0039, M11), and
`config.json` `format` 1 (`config.CONFIG_FORMAT`, ADR-0083). Format 1 of the bundle, the labels and `state.json` is not read (ADR-0097).
The bundle always holds `differences.json` and `usr-etc-sums.json` (`bundle.REQUIRED_BY_FORMAT`): a bundle without them is damaged.
The manifest of a savepoint of `home` is format 1, named on its first line and made by `atom-restore/manifest.sh` on the same disk (E.22, ADR-0088).
The golden files of what this version writes are `tests/fixtures/disk-format-2/`; its writer's inputs are frozen
beside them in `tests/fixtures/disk-format-inputs/`, data of the test and not the recordings of the host (E.15).

