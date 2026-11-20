## 10. Milestones

| # | Content | Done when |
|---|---|---|
| M0 | Host fixes by the user: pool UUID in fstab; list nested subvolumes; read `/etc/crypttab`; locate AmneziaVPN settings | open questions Q1–Q3 answered |
| M1 | Skeleton, command runner, preflight, `capture`, unit tests | bundle produced on the host; level-1 tests pass. **Status 2026-11-15: done.** 98 unit tests pass; a real `sudo smartsnap capture` produced a bundle of 15 files with no warnings; all non-synthetic fixtures are recordings. New open question from the recorded diff: Q13 (needed before M5) |
| M2 | `install`, `disk enroll`, generated btrbk configs, units, `send`, `check`, notifications, `exclude` | T-plug, T-foreign, T-notify pass on the host with a real disk. **Status 2026-11-16:** every command is implemented (steps 1 to 7: generated files, `exclude`, `install`, `snapshot`, `notify` and `check`, `disk enroll` and `disk list`, `send`); `disk adopt` is a stub that belongs to M5 (C4). Level-1 tests pass. On the host: `tools/loop-test.sh` passes (2026-11-16); the first real `send` worked (E.16), led to `target_preserve_min latest`, and that fix is confirmed on the host; T-foreign and T-plug (leftovers of a pulled disk, started by udev) passed on the host; the notification from the udev-started service was seen; not seen: an interruption in the middle of a long transfer (E.16). **Status: M2 is done** |
| M3 | `status`, `list`, `restore path` | T-portable passes; a file and a `var` directory restored on the host. **Status 2026-11-16:** `list`, `restore path` and `status` are implemented (E.17), level-1 tests pass; T-portable and the restores of a file and of a `var` directory passed on the host, **M3 is done**; `space` and the budget of `status` (5.8) are not part of it, they wait for T-ballast |
| M4 | VM harness | base image built; a no-op test runs unattended |
| M5 | `restore system` | T-swap, T-chain, T-chain-absence, T-etc, T-ids, T-resume, T-full, T-other-machine pass |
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
| Q4 | Does `mv -T --exchange` work on mounted subvolumes on this kernel? | T-swap |
| Q5 | Does btrbk treat an absent target path exactly as read from the source (cleanup skipped)? Confirms the need for two configs | T-chain-absence, comparing one and two configs |
| Q6 | `send_compressed_data` or recompression on the target? | man page, measurement in VM |
| Q7 | Does `runuser` + session bus work under SELinux from a system service? | T-notify |
| Q8 | Which partition layout does the current live-ISO installer produce by default? | building the base VM image (M4) |
| Q9 | Fix compression via `rootflags`? One report of a broken system after this change | try in the VM first; separate from smartsnap |
| Q10 | Which filesystem features does a fresh `mkfs.btrfs` enable, and what is the oldest kernel that can mount the backup disk? | `btrfs inspect-internal dump-super` on the enrolled disk; T-portable |
| Q12 | Is `btrfs subvolume find-new` accurate and cheap enough as the hourly measure of written data (output format, cost on a large `home`, behaviour with reflinked copies)? Fallback: growth of pool usage between snapshots, corrected for snapshot expiry | T-ballast |
| Q13 | **Decided 2026-11-15: option (c), with the default taken from a comparison with the fresh system's own diff (7.6).** The question was: how should 7.6 choose files from `config-diff`? The recorded diff (E.7) shows that a never-list of 12 files leaves 79 mostly generated files. Options: (a) extend the never-list by pattern for the groups of E.7; (b) invert to an allowlist of path prefixes; (c) hybrid: never-list for the groups that are always wrong (accounts, install-specific, image bookkeeping, policy store, runtime state), and the rest shown grouped in the plan for confirmation. Recommendation: (c), default action "take" for unlisted files, because an allowlist would silently drop user changes in places nobody thought of (`sudoers.d`, `ssh`, `udev/rules.d`, `sysctl.d`) | closed by decision; the assumption behind it is Q14 |
| Q14 | Does a fresh installation's `config-diff` contain most of the 79 generated files of the recorded diff (E.7)? Assumed, not checked: some files appear only after a service first runs | T-etc-fresh on the base VM image (M4/M5) |
| Q15 | Should a later version ship a catalog of known heavy locations and propose exclusions at installation? Deferred on 2026-11-15 as over-engineering for one machine whose exclusions are Steam and caches. Reasons to revisit: other people use the tool and do not know what to exclude, or the change-rate notices keep pointing at the same kinds of directories (for example build directories in projects). If revisited, add sources in order of cost: conventions (`~/.cache`, Flatpak `cache` directories), asking the programs (Steam `libraryfolders.vdf`, `podman info`, libvirt pools), `CACHEDIR.TAG` markers, hand-written entries. Knowing a program's path does not say what is disposable: on the development machine the Flatpak list accounts for under 1 GiB of 14 GiB in `home` | decide after M6 from real usage |
| Q16 | During a long first transfer the hourly `snapshot` waits for the lock for 10 minutes, fails and notifies, every hour (E.16): the smartsnap lock is held by `send` throughout, and btrbk's own lock is shared by both configs on purpose (E.8). Options: `snapshot` that finds `send` holding the lock skips quietly (exit 0, a line in the journal; `check` already warns when the last snapshot is older than a day); or `send` takes the lock only around its short steps and uses a second btrbk lock. Recommendation: the first, the smaller change | the first real full transfer shows how long it takes and whether the notifications really come every hour |
| Q17 | **Closed 2026-11-19: no timer.** The disk is not always connected, so the plug-in event of the udev rule (E.8) is the trigger; the question was whether a disk that stays plugged in needs one | decided by the user |
| Q18 | **The history must never be able to take the space the live data needs** (user, 2026-11-19). A snapshot of the current state costs nothing extra, but what is deleted or overwritten afterwards stays allocated until the last snapshot that holds it expires (5.8), and the pool is the system disk: when it is full btrfs cannot even delete a file. Measured on the development machine on 2026-11-19: live data 68.4 GiB (home 36.0, var 11.5, root 20.9), used on the pool 75 GiB, so the retained history is about 7 GiB; the 20 GiB that appeared in three days is live data (`~/Desktop`), not history. Today only `check` guards this, once a day, at `min_free_local_gib` 30. Options: (A) visibility: record the pool usage at every snapshot, show the trend and the date the pool fills up in `status`, and warn from `check` when that date is near; (B) A plus a floor: `snapshot` takes no new snapshot below a hard minimum of free space (a snapshot needs metadata room) and notifies as critical; (C) B plus an emergency shortening of the local retention done by btrbk (`--override`), never by smartsnap, which deletes no subvolume (section 8). Recommendation: B; C only if real use shows the need | decided by the user |
| Q11 | Should a later version prune old snapshots automatically when free space runs out, never touching the latest common parent? | decide after M6 from real usage; needs no quotas, only free-space readings |

---

