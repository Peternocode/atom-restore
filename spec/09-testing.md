## 9. Testing

### 9.1 Levels

1. **Unit tests, no root.** Parsing of `config-diff`, `rpm-ostree status`, `lsblk`, btrbk snapshot names; snapshot selection by date; `/etc` filter; id remapping; machine match; plan rendering. Run against fixture files and directory trees.
2. **VM integration.** Bazzite in QEMU/KVM with two virtual disks, driven over SSH. QEMU runs in a rootless container; no host packages and no host root. VM disks live in a nested no-CoW subvolume excluded from snapshots.
3. **Host, non-destructive only.** `capture`, `snapshot`, `send` to a real USB disk, `restore path --to <scratch>`, `restore system --dry-run`. A real `restore system` is not run on the working machine, except the one supervised run of M12, after a full image of its disk (ADR-0041).

**The run of M12** (the user, on the working machine; 10.4). Two runs. The first, seen 2026-12-09: offline it stopped at a
boot (Q41), with the network it went through phases A and B without the report of C (Q43). The second, 2026-12-14,
offline: it stopped at C1 (E.21), and after the fix ran to the end, the checks of C6 passed. What it found is fixed or
written down (E.21; open: Q55). Before the milestone was closed: all thirteen VM tests passed on `833d1a4`; after it only
`blackbox` changed, and `test_black_box` passed (E.20); no full run was made after that change (user, 2026-12-14).

Levels 2 and 3 are not a luxury when level 1 agrees with the spec: the unit tests compare the code with the spec, so a
spec that is wrong makes both wrong together, and only the real system checks the spec itself (example: the question
`Reboot now?` that the restore asks since E.21, found by the VM tests on 2026-11-24 when the older scenarios did not
answer it).

The base VM image is produced once by running the real Bazzite installer (LUKS, default btrfs layout) and kept as a qcow2 backing file; each test starts from an overlay.

### 9.2 Named tests

| Id | Checks |
|---|---|
| T-swap | Exchange of mounted `home`/`var` with `mv -T --exchange`; next boot mounts the new subvolumes |
| T-chain | After `restore system`, the next `home` send is incremental |
| T-mirror | After a `send` the SSD holds one mirror snapshot per subvolume and the disk the newest plus those of the last `target_keep` days; a file deleted before a send is gone from the SSD after it and from the disk `target_keep` days later; a send after a long absence of the disk is incremental (the parent was kept on both sides) |
| T-savepoint | A savepoint taken with the disk absent is sent by the next `send`, incrementally (3.4); mirror sends never remove it on either side; `list` and `restore path --date` find it; its label survives on the disk |
| T-timer | `send --if-connected` with no enrolled disk does nothing and exits 0; with an enrolled disk plugged in and spun down it wakes the disk and sends |
| T-plug | Attaching the enrolled disk starts `send`; detaching mid-transfer leaves a state that the next run cleans up |
| T-notify | A notification reaches a logged-in desktop session; no error without a session |
| T-foreign | An unenrolled disk, and a disk with a wrong marker, are never written to |
| T-busy | The restore while the system holds the lock of the tools (`/sysroot/ostree/lock`, as an update does; ADR-0112): it says it waits, waits to the end and goes on to A0 and the end of phase A (`vmtests/test_busy.py`; the lock is held by a process, as an update cannot be made without a network; a real `rpm-ostree kargs` was waited for by hand, and it ends with a staged deployment that A0 refuses) |
| T-hands-off | Work on the backup disk by hand (resizing its partition, LUKS and btrfs) with atom-restore kept from starting (ADR-0110): **before** `sudo touch /run/atom-restore.hands-off`, **after** `sudo rm` of it, or a reboot (`render.HANDS_OFF`, `render.HANDS_ON`; `README.txt` on the disk names both). Three cases, in the VM, with the LUKS container on a partition as on the development machine (`vmtests/test_hands_off.py`): held, neither the udev rule nor the timer starts a `send`; not held, resizing the partition starts none; a disk open by hand is left alone |
| T-etc | One file for every row of the 7.6 tables behaves as specified: a rule of the list (not transferred), absent from the fresh diff (taken), identical (skipped), different on both systems (kept by the rule `written by both systems`, listed), the identity taken when it is kept, and **a file changed both by the system and by the user** (**a profile of the same name on both systems that differs in `[ipv4] dns`**, the AmneziaVPN case: the new file is kept, the plan lists `ipv4.dns` with its value, hides a `psk` in the same file, and the switch for that one file takes the old one); a directory entry with children is handled as one item; a `D` entry is listed only; labels are correct after `restorecon`; **the template** (section 8): accepted with Enter, changed by toggling numbers, an unknown answer asked again, `q` and Ctrl-C stop without a change (exit 4), a rerun shows the plan with the earlier answers and asks `Apply?` once more |
| T-etc-fresh | On the base VM image, the fresh `config-diff` contains most of the 79 non-decision files of the recorded diff (E.7); the list of those that it lacks decides which patterns move into the never-transferred groups (Q14) |
| T-var | The backup's `var` (7.5) is received whole, with this system's version of the rows of the list; `--var-keep` keeps one more path; a path a rule keeps already is refused (exit 3); too little room on the SSD stops before anything is received; on another machine (the identity new) `lib/bluetooth`, `lib/fprint`, `lib/boltd` are this system's |
| T-ids | A deliberately shifted system UID in a taken `var` directory is detected and remapped |
| T-full | End to end: populate a source VM with the data set of E.20 (files, Flatpak, containers, `/etc` edits, `var` entries, a kernel argument, a savepoint), back up, then restore onto a new overlay of the base image, which stands for the replaced and reinstalled system disk (E.20); assert the manifest of E.20, container start, and no failed units besides those of the fresh system (E.19) |
| T-other-machine | Same as T-full with different DMI values (SMBIOS type 1 of the target VM, E.20); the identity is new by default, and the hardware-bound directories and the identity of `/etc` are this system's |
| T-diff | The restored system against the backup, by the recipe of standard tools the person runs (E.22, ADR-0088), over `home`, `var` and `/etc`: every difference is explained by a rule of the list the backup carries (and is then not the backup's), by a step of the restore that the spec describes, or by a row of the noise; a rule is not contradicted by the backup's entry coming; the kernel arguments, the accounts and the image of the source are there; the failed units are those of the fresh system (E.20) |
| T-portable | `list` and `restore path --backup-root` on a non-Bazzite live system |
| T-exclude-guard | `exclude add` on a Steam directory at or above `steamapps` asks for confirmation; `check` warns when a recorded exclusion has become a plain directory; a restore leaves `NOT-BACKED-UP.txt` in each recreated subvolume |
| T-resume | Kill `restore system` between steps; rerun completes without repeating finished steps |

Not covered by the VM: Secure Boot MOK enrollment, the nvidia driver, real Bluetooth pairings, hardware-specific kernel arguments, real USB behaviour (covered on the host by T-plug with a real disk).

---

