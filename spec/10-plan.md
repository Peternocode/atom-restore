## 10. Milestones

| # | Content | Done when |
|---|---|---|
| M0 | Host fixes by the user: pool UUID in fstab; list nested subvolumes; read `/etc/crypttab`; locate AmneziaVPN settings | open questions Q1–Q3 answered |
| M1 | Skeleton, command runner, preflight, `capture`, unit tests | bundle produced on the host; level-1 tests pass. **Status 2026-11-15: done.** 98 unit tests pass; a real `sudo smartsnap capture` produced a bundle of 15 files with no warnings; all non-synthetic fixtures are recordings. New open question from the recorded diff: Q13 (needed before M5) |
| M2 | `install`, `disk enroll`, generated btrbk configs, units, `send`, `check`, notifications, `exclude` | T-plug, T-foreign, T-notify pass on the host with a real disk. **Status 2026-11-16:** every command is implemented (steps 1 to 7: generated files, `exclude`, `install`, `snapshot`, `notify` and `check`, `disk enroll` and `disk list`, `send`); `disk adopt` is a stub that belongs to M5 (C4). Level-1 tests pass. On the host: `tools/loop-test.sh` passes (2026-11-16); the first real `send` worked (E.16), led to `target_preserve_min latest`, and that fix is confirmed on the host; T-foreign and T-plug (leftovers of a pulled disk, started by udev) passed on the host; the notification from the udev-started service was seen; not seen: an interruption in the middle of a long transfer (E.16). **Status: M2 is done** |
| M3 | `status`, `list`, `restore path` | T-portable passes; a file and a `var` directory restored on the host. **Status 2026-11-16:** `list`, `restore path` and `status` are implemented (E.17), level-1 tests pass; T-portable and the restores of a file and of a `var` directory passed on the host, **M3 is done**; `space` and the budget of `status` (5.8) are not part of it, both were dropped with D9 |
| M3.5 | The mirror (D9): one btrbk config with the `mirror` and `savepoint` groups (5.3), snapshot inside `send`, `send --if-connected` and its daily timer, `savepoint create` and `savepoint list` (5.9), `list` marks savepoints; `snapshot`, `space`, the hourly timer and `[retention]`/`[budget]` removed; `install` replaces the old units and configs on a machine that has them. Notes E.8, E.12, E.16 and E.17 rewritten, E.18 for savepoints. On the host the first mirror `send` lets btrbk remove the old hourly snapshots on the SSD and thin the disk to `target_keep`: that is the intended purge, shown to the user with `btrbk … run -n` before it happens | T-mirror, T-savepoint, T-timer pass on the host; level-1 tests pass. **Status 2026-11-20:** implemented (E.18, and the notes it names); level-1 tests pass, lint passes. On the host: the first mirror sends, Q20, `savepoint create` and `remove` on this machine, T-timer without a disk (E.18); T-mirror and T-savepoint passed. **2026-11-21:** T-timer passed with the disk left plugged in and spun down (E.18). M3.5 done |
| M4 | VM harness | base image built; a no-op test runs unattended. **Status 2026-11-21:** `tools/vm.py` and its QEMU image (E.19); `~/VMs` excluded with no-CoW; the base image installed with the real installer (driven over QMP, E.19), sealed; `vm.py noop` passed unattended in 42 s (LUKS unlocked by credential, ssh as root, journal over vsock, power-off, overlay removed). Q8 answered. **M4 is done** |
| M5 | `restore system` | T-swap, T-chain, T-etc, T-ids, T-resume, T-full, T-other-machine pass. **Status 2026-11-21:** plan of the VM tests and data set (E.20), Q22 decided (7.2); harness additions done (shared backup disk, SMBIOS, copying the build, reboot); T-swap passed (Q4) and T-etc-fresh measured (Q14), both in `vmtests/`. `restore system`: the steps, the pool, phase A and phase B for `home` written (E.21) and passed end to end in the VM (`vmtests/test_restore.py`, E.20). B6 (`/etc`, 7.6) written (E.21) and passed in the VM with T-etc (E.20); phase A moved to `restore_os`. Next: `var` (B7, 7.5), then T-hands-off (9.2), then the reboot B9, phase C |
| M6 | README on disk, user documentation, one supervised drill of level 3 | drill completed and written up |

### 10.1 Where to start

M0 and M1 are independent and start in parallel; nothing in M1 needs the answers from M0.

M0, run by the user (results go into Appendix A):

```
sudo btrfs subvolume list /var/mnt/btr_pool
sudo cat /etc/crypttab
sudo sed -i 's/^UUID=b9b80d18-072c-45b0-b7c7-df942d5f3c1b \/var\/mnt\/btr_pool/UUID=fb6940c7-716a-4e33-8975-a1384c9c7ae1 \/var\/mnt\/btr_pool/' /etc/fstab
distrobox enter --root vpn-root -- sh -c 'find / -xdev -iname "*amnezia*" 2>/dev/null'
```

M1, first working session:

1. `git init` in the project directory; ignore `*.iso` and VM images.
2. Repository layout:

   ```
   smartsnap            development launcher: runs src/ in place (`sudo ./smartsnap capture`)
   src/smartsnap/       the package; unit and README templates are embedded as strings (E.10)
   tools/build.py       builds build/smartsnap, the single-file zipapp that is installed and put on the disk
   tests/               unittest modules (standard library only; nothing to install on the host)
   tests/fixtures/      captured outputs of rpm-ostree, ostree, lsblk, btrfs, findmnt
   spec/                the specification (spec/README.md is its index)
   ```

3. Order of implementation inside M1: command runner with dry-run and logging → argument parser with all commands of section 8 as stubs returning exit code 3 → preflight (2.3) → `capture` (5.4) → tests for the parsers.
4. Fixtures are recorded from this machine once; commands that need root are run by the user and their output saved to `tests/fixtures/`.

Development workflow: the assistant has no root on the host. Code that needs root is exercised either by the user running `sudo ./smartsnap <command>` and pasting the output, or in the VM from M4 on. For that reason M4 may be pulled forward to directly after M1 if the back-and-forth becomes slow.

Details intentionally left to implementation, to be written into this document when they are fixed: full text of the unit files and the udev rule, JSON schemas of `manifest.json`, `machine.json`, `subvolumes.json` and `state.json`, wording of notifications.

---

## 11. Open questions

| # | Question | Closed by |
|---|---|---|
| Q1 | Which nested subvolumes exist now? **Answered 2026-11-15: none** inside `home` or `var`; top level holds `root`, `home`, `var` and three `home` snapshots in `_btrbk_snap` (`1557`, `1600` from 14 Nov and `20261115T0002` from the old daily timer) | `sudo btrfs subvolume list /var/mnt/btr_pool` (M0) |
| Q2 | **Partly answered 2026-11-15.** The installation lives inside the container, that is in `/var/lib/containers`: `/opt/AmneziaVPN`, the unit `/etc/systemd/system/AmneziaVPN.service` with its enabled symlink, `/usr/local/bin/AmneziaVPN`, `/var/log/AmneziaVPN`. None of these paths is in the host's `config-diff`, which agrees. The search used `find -xdev`, which cannot see the host `home` bind-mounted into the container, so where the profiles and keys are was open. A search of the host `home` found `~/.config/AmneziaVPN.ORG/AmneziaVPN.conf` together with the autostart entry, launchers and icon: the client profiles are in `home` and therefore in every `home` snapshot. The file's content was not opened, so it is still unknown whether the keys are in it and whether the service inside the container keeps anything of its own. For `lib/containers` this means that on this machine a working AmneziaVPN comes back only with the container (or with the recipe and the installer). Original question: Where does the AmneziaVPN service keep its settings: in `home` or inside the rootful container? Decides whether `lib/containers` is taken by default on this machine | inspection inside `vpn-root` (M0) |
| Q3 | **Answered 2026-11-15:** one line, `luks-b9b80d18-… UUID=b9b80d18-… none discard,x-initrd.attach` (passphrase at boot, no key file). It is never transferred (7.6) and needs no special handling. Original question: What does the current `/etc/crypttab` contain? | `sudo cat /etc/crypttab` (M0) |
| Q4 | **Answered 2026-11-21: yes.** T-swap in the VM exchanged the mounted `home` and `var` with `mv -T --exchange`; the running system kept its subvolumes, the next boot mounted the new ones, no new failed units (E.20). The fallback of 7.4 (two renames) is not needed on this kernel. Original question: does `mv -T --exchange` work on mounted subvolumes on this kernel? | T-swap |
| Q5 | **Moot since D9 (2026-11-20):** btrbk runs only with the disk present, so the case of an absent target with one config does not arise. Original question: does btrbk treat an absent target path exactly as read from the source (cleanup skipped)? | D9 |
| Q6 | `send_compressed_data` or recompression on the target? | man page, measurement in VM |
| Q7 | Does `runuser` + session bus work under SELinux from a system service? | T-notify |
| Q8 | **Answered 2026-11-21 (base VM image, E.19):** the same as the development machine: EFI 600 MiB, `/boot` ext4 2 GiB, the rest LUKS2 with btrfs subvolumes `root`, `home`, `var` at the top level, mounted by `subvol=`. The fresh fstab has no line for the pool top level. Original question: which partition layout does the current live-ISO installer produce by default? | building the base VM image (M4) |
| Q9 | Fix compression via `rootflags`? One report of a broken system after this change | try in the VM first; separate from smartsnap |
| Q10 | Which filesystem features does a fresh `mkfs.btrfs` enable, and what is the oldest kernel that can mount the backup disk? | `btrfs inspect-internal dump-super` on the enrolled disk; T-portable |
| Q12 | **Dropped with D9 (2026-11-20):** there is no change-rate budget to measure (5.8). The question was whether `btrfs subvolume find-new` is accurate and cheap enough as the hourly measure of written data | D9 |
| Q13 | **Decided 2026-11-15: option (c), with the default taken from a comparison with the fresh system's own diff (7.6).** The question was: how should 7.6 choose files from `config-diff`? The recorded diff (E.7) shows that a never-list of 12 files leaves 79 mostly generated files. Options: (a) extend the never-list by pattern for the groups of E.7; (b) invert to an allowlist of path prefixes; (c) hybrid: never-list for the groups that are always wrong (accounts, install-specific, image bookkeeping, policy store, runtime state), and the rest shown grouped in the plan for confirmation. Recommendation: (c), default action "take" for unlisted files, because an allowlist would silently drop user changes in places nobody thought of (`sudoers.d`, `ssh`, `udev/rules.d`, `sysctl.d`) | closed by decision; the assumption behind it is Q14 |
| Q14 | **Answered 2026-11-21: yes, all of them** (T-etc-fresh on the base VM image, 7.6, E.20): every generated file of the recorded diff is in the fresh diff; only the user's decisions are absent. No pattern moves into the never-transferred groups. Original question: does a fresh installation's `config-diff` contain most of the 79 generated files of the recorded diff (E.7)? | T-etc-fresh on the base VM image (M4/M5) |
| Q15 | Should a later version ship a catalog of known heavy locations and propose exclusions at installation? Deferred on 2026-11-15 as over-engineering for one machine whose exclusions are Steam and caches. Reasons to revisit: other people use the tool and do not know what to exclude, or the change-rate notices keep pointing at the same kinds of directories (for example build directories in projects). If revisited, add sources in order of cost: conventions (`~/.cache`, Flatpak `cache` directories), asking the programs (Steam `libraryfolders.vdf`, `podman info`, libvirt pools), `CACHEDIR.TAG` markers, hand-written entries. Knowing a program's path does not say what is disposable: on the development machine the Flatpak list accounts for under 1 GiB of 14 GiB in `home` | decide after M6 from real usage |
| Q16 | **Moot since D9 (2026-11-20):** there is no hourly snapshot to wait for the lock of a long `send`. The savepoint command waits for the lock like `send` does (E.12) and says so | D9 |
| Q17 | **Reopened and decided 2026-11-20: a timer.** The first answer (2026-11-19, no timer) missed the case behind the user's complaint: a disk that stays plugged in and has spun down never produces a plug-in event, so its backup grew stale. `smartsnap-send.timer` (`send_every`, default daily) runs `send --if-connected` (5.5) | decided by the user |
| Q18 | **Closed by D9 (2026-11-20).** The history must never be able to take the space the live data needs (user, 2026-11-19). Under D9 the SSD holds only what changed since the last send plus the savepoints (5.8), so the only guard left is the free-space threshold of `check` (5.6). Measured before D9 on 2026-11-19: live data 68.4 GiB, used on the pool 75 GiB, about 7 GiB of history | D9 |
| Q11 | **Moot since D9 (2026-11-20):** there are no old snapshots to prune besides the savepoints, which are the user's. Original question: should a later version prune old snapshots automatically when free space runs out? | D9 |
| Q19 | **Decided 2026-11-20 (user): option (a).** `savepoint remove <name>` is the one command that deletes a subvolume: confirmation with the label, the date and the space it frees; the SSD copies go at once, the disk copies at once if the disk is connected, otherwise at its next `send` (5.9). Option (b), no command and `btrfs subvolume delete` by hand, was rejected: a savepoint that is hard to remove is a tail the user cannot get rid of | decided by the user |
| Q20 | **Answered 2026-11-20 on the host:** btrbk 0.32.7 accepts the two sections per subvolume, `btrbk run mirror` leaves the savepoints alone on the SSD and the disk, and `btrbk resume savepoint` sends a savepoint incrementally against the mirror snapshots (`>>>`); `btrbk snapshot` needs `--preserve` when the disk is not mounted (E.18). Original question: do the group layout of 5.3 and the savepoint transfer work as read in the source? | host run (E.18) |
| Q21 | **Two disks used in turn** (5.6 allows it). The SSD keeps one mirror snapshot, the parent of the disk sent to last, so the other disk gets a full transfer each time it comes back (no data loss, time and, briefly, twice the space on that disk). Option: a snapshot directory per disk (`_btrbk_snap/<disk>/`), one parent per disk, at the cost of one mirror snapshot per disk on the SSD | when a second disk is actually used |
| Q22 | **Decided 2026-11-21 (user): option (a), see 7.2.** `restore system` mounts the pool top level itself and adds its fstab line, shown in the plan. Found in M4: a fresh fstab has no line for it (E.19), which would also block C4, because the checks of 2.3 require the pool mounted and `install` only warns about a missing line (E.11). Rejected: (b) stop and print the commands, because the line follows from the layout already decided and is not the person's choice | decided by the user |
| Q23 | **Steam downloads and an excluded `common`** (found 2026-11-21 on the host: `install` listed 17 GiB under `steamapps/downloading/400750`, a game being downloaded, inside the `home` snapshot). Steam assembles a download in `steamapps/downloading/` and then moves it into `steamapps/common/`. When `common` is its own subvolume (5.7), that move crosses a subvolume boundary, where `rename` fails with `EXDEV` on btrfs: does Steam fall back to a copy (slower, twice the space for a moment), or does the update fail? The answer decides whether `downloading` (and `temp`) join the table of 5.7, or whether the layout there changes. Until then a running download enters the snapshots | the first game update on the host after `common` is excluded |

---

