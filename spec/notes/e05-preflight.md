### E.5 Preflight

Seven checks, all reported on failure (not only the first): ostree system; booted from a container image (`rpm-ostree status --json` read by `parse_rpm_ostree_status`, whose refusal of an ostree branch names it; Q26, 2026-11-26); root; top-level subvolumes found with `btrfs subvolume list <pool>` and `top level 5` (skipped, reported as failed, when not root); a btrfs fstab line with `subvol=<name>` for each configured subvolume; `findmnt -M <pool>` shows btrfs with `subvolid=5`; btrbk at least 0.32 (major.minor comparison).

**The pool, decided once (2026-11-21).** Two facts about the pool are tested in one place each, and every command asks that place:

- *Mounted*: `findmnt -J -M <pool>` shows btrfs with `subvolid=5` (`preflight.pool_mount_problem`; the check of 2.3 above, and `restore system` before and after it mounts the pool, E.21).
- *Its fstab line is right* only as `UUID=<btrfs UUID of the system's file system>`, compared without regard to case; that UUID is read at `/sysroot` (`context.system_device`, E.21: `/` is composefs). Any other source of a line for the pool (the UUID of the LUKS container, a `LABEL=`, a device name) is wrong (`context.pool_fstab`). `install` reports a missing or wrong line and never changes fstab (E.11); `restore system` adds a missing one and stops on a wrong one (E.21).
