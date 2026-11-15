### E.5 Preflight

Six checks, all reported on failure (not only the first): ostree system; root; top-level subvolumes found with `btrfs subvolume list <pool>` and `top level 5` (skipped, reported as failed, when not root); a btrfs fstab line with `subvol=<name>` for each configured subvolume; `findmnt -M <pool>` shows btrfs with `subvolid=5`; btrbk at least 0.32 (major.minor comparison).

