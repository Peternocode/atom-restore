## 9. Testing

### 9.1 Levels

1. **Unit tests, no root.** Parsing of `config-diff`, `rpm-ostree status`, `lsblk`, btrbk snapshot names; snapshot selection by date; `/etc` filter; id remapping; machine match; plan rendering. Run against fixture files and directory trees.
2. **VM integration.** Bazzite in QEMU/KVM with two virtual disks, driven over SSH. QEMU runs in a rootless container; no host packages and no host root. VM disks live in a nested no-CoW subvolume excluded from snapshots.
3. **Host, non-destructive only.** `capture`, `snapshot`, `send` to a real USB disk, `restore path --to <scratch>`, `restore system --dry-run`. A real `restore system` is never run on the working machine.

The base VM image is produced once by running the real Bazzite installer (LUKS, default btrfs layout) and kept as a qcow2 backing file; each test starts from an overlay.

### 9.2 Named tests

| Id | Checks |
|---|---|
| T-swap | Exchange of mounted `home`/`var` with `mv -T --exchange`; next boot mounts the new subvolumes |
| T-chain | After `restore system`, the next `home` send is incremental |
| T-chain-absence | Snapshots continue and are pruned with the target absent; chain survives an absence shorter than local retention; a longer absence produces a full send, not an error |
| T-plug | Attaching the enrolled disk starts `send`; detaching mid-transfer leaves a state that the next run cleans up |
| T-notify | A notification reaches a logged-in desktop session; no error without a session |
| T-foreign | An unenrolled disk, and a disk with a wrong marker, are never written to |
| T-etc | One file for every row of the 7.6 tables behaves as specified: never-transferred group, absent from the fresh diff (taken), identical (skipped), different (kept, listed), known user setting that differs (taken), and **a file changed both by the system and by the user** (for example `NetworkManager/system-connections/Wired connection 1.nmconnection`, which differs only in `connection.uuid` and `connection.timestamp`, so the old one is treated as equal and nothing is offered; **and a profile of the same name on both systems that differs in `[ipv4] dns`**, the AmneziaVPN case: the new file is kept, the plan lists `ipv4.dns` with its value, hides a `psk` in the same file, and the switch for that one file takes the old one); a directory entry with children is handled as one item; a `D` entry is listed only; labels are correct after `restorecon` |
| T-etc-fresh | On the base VM image, the fresh `config-diff` contains most of the 79 non-decision files of the recorded diff (E.7); the list of those that it lacks decides which patterns move into the never-transferred groups (Q14) |
| T-ids | A deliberately shifted system UID in a taken `var` directory is detected and remapped |
| T-full | End to end: populate (Flatpak, rootful container, `/etc` edits, files), back up, replace the system disk, reinstall, restore; assert files, container start, no failed units |
| T-other-machine | Same as T-full with different DMI values; hardware-bound directories are not offered |
| T-portable | `list` and `restore path --backup-root` on a non-Bazzite live system |
| T-ballast | The rate from `find-new` matches the growth of used space within a tolerance; a new large file and an in-place rewrite of an existing file both raise it and are named in the notice; writes inside an excluded subvolume do not; deleting the file frees space only after the holding snapshots are gone |
| T-exclude-guard | `exclude add` on a Steam directory at or above `steamapps` asks for confirmation; `check` warns when a recorded exclusion has become a plain directory; a restore leaves `NOT-BACKED-UP.txt` in each recreated subvolume |
| T-resume | Kill `restore system` between steps; rerun completes without repeating finished steps |

Not covered by the VM: Secure Boot MOK enrollment, the nvidia driver, real Bluetooth pairings, hardware-specific kernel arguments, real USB behaviour (covered on the host by T-plug with a real disk).

---

