### E.2 Schemas (bundle format 1)

`manifest.json`:

```json
{"format": 1, "smartsnap_version": "0.1.0-m1", "created": "2026-11-15T10:00:00Z", "hostname": "…",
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

`image_name(reference)` strips the transport and tag (`ghcr.io/ublue-os/bazzite-nvidia-open`); step A2 compares these names.

