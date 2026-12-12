# atom-restore: design specification

**Status:** draft 1, 2026-11-15. Supersedes the design sections of `history/smart-snap-report.en.md`, which remains as the discussion journal.
**Target system:** Bazzite (Fedora Atomic, ostree/bootc) on btrfs inside LUKS; the other Fedora Atomic Desktops are a secondary goal (2.1).

Every factual claim below carries one of three marks:

- **[host]** verified on the development machine on 2026-11-14/15;
- **[doc]** taken from upstream documentation or source code (see Appendix D);
- **[test]** an assumption that a named test in section 9 must confirm before the feature counts as done.

---

## 1. Summary

atom-restore is a tool that backs up and restores the working state of a system (the user's data, `/etc`, the applications) for Bazzite; the other Fedora Atomic Desktops are a secondary goal (2.1). Snapshots, transfer and retention are done by btrbk (D1). The image is managed by the system's own tools: atom-restore only records which image it was and asks them to bring it back (it neither builds nor rolls back an image, 2.2; the tools today are `rpm-ostree` and `ostree admin` on the ostree backend, E.10; another backend is Q25). atom-restore itself does what neither they nor btrbk do (ADR-0036):

1. capture system state that lives outside the snapshotted subvolumes (`/etc`, image reference, kernel arguments, package and Flatpak lists);
2. run backups on events (the backup disk plugged in, its timer (`send_every`, 5.5) that finds it connected) and report results and problems;
3. restore single paths from any snapshot, on any Linux system;
4. restore a full working state onto a freshly installed Bazzite.

Decisions that shape everything else:

| # | Decision |
|---|---|
| D1 | btrbk is the engine of the backup; atom-restore never reimplements its snapshots, transfer or retention. Where btrbk has no function, atom-restore calls btrfs directly: the restore receives a snapshot with `btrfs send \| btrfs receive` (B1, 3.4: btrbk has no restore). |
| D2 | `home` and `var` are both snapshotted and sent. Snapshotting `var` is nearly free; it is insurance for state nobody wrote a recipe for. |
| D3 | A system is restored **from lists and recipes** (image, `/etc` diff, Flatpak list, container recipes) plus the `home` snapshot. From the `var` snapshot only explicitly named directories are taken. There is no automatic classification of `var` in version 1. |
| D4 | What goes into snapshots is decided per category by value, weight and recoverability (section 2.4). Heavy, re-downloadable data is excluded by placing it in nested subvolumes. |
| D5 | The backup disk is LUKS2 with two key slots: a passphrase the user knows and a key file on the encrypted system disk. |
| D6 | Disks are identified only by UUID after an explicit enrollment step. atom-restore never formats or writes to a disk it was not told to enroll. |
| D7 | Nothing is ever deleted automatically during a restore, except its own unfinished receive, named in the plan (ADR-0129). Every destructive step is planned, shown, confirmed, verified, and leaves the previous state in place under a new name. |
| D8 | `list` and `restore path` run on any Linux with Python 3 and btrfs; the other commands refuse to run outside a supported Bazzite layout. |
| D9 | **The backup is a mirror, not an archive** (user, 2026-11-20). A snapshot is taken only when a backup disk is connected, just before it is sent. The SSD keeps only the last sent snapshot (the parent of the next incremental transfer) and the disk keeps the current state plus the first send of today and of yesterday (`target_keep`, default `1d`, 5.3). What is deleted is gone from everywhere within days: there is no long tail of deleted data. History beyond that exists only as **savepoints** that the user takes and removes by hand (5.9). Booting and logging in do not depend on old states of `home` or `var` (the image is rolled back by `rpm-ostree`), so a system restore needs only the latest state (section 7). |

---

## 2. Scope

### 2.1 Goals

- A backup that is as complete as practical: user data, system configuration, and the system state worth keeping.
- Restore onto a fresh installation using only the backup disk, which carries the tool itself.
- **The restore never leaves the receiving system unable to boot or to work** (user, 2026-11-28; ADR-0066): the
  backup fills it with the person's data and settings as far as that holds; where they conflict, the receiving
  system wins and the person is told what was not brought back. The mechanism is M15.
- **The program checks the result of what it does** (end-to-end), and **does not change or work around others' code**,
  the system's or what it carries (btrbk): a defect is reported to its project (upstream first; user, 2026-12-05;
  ADR-0105).
- **What the program does by itself is judged by what happened** (user, 2026-12-05; ADR-0109): (1) a thing is checked
  by its state and result, not by its setting ("the timer runs, the last backup was then", not "enabled"); (2) a
  missing success is a reason to warn, and what notices it does not depend on what it watches, as far as one machine
  without a network allows: where nothing runs, nothing warns; (3) what must outlive a reboot is checked after one;
  (4) a change of a decision names the properties already shown that it touches, and they are shown again.
- **What a decision assumes of the system is written down and checked** (user, 2026-12-05; ADR-0113): a claim about
  the system the program runs on (a place, a tool, a state, an order) is an assumption, and the record of the
  decision says how it was checked on a recorded system or that it was not. Two questions come first: what else on
  this system acts on the same resource, and when is the resource available (at which point of a boot, under which
  conditions).
- Backups driven by events rather than only by the clock, with visible success and failure.
- No changes to the OS image: no layered packages.
- **Bazzite first, the other Fedora Atomic Desktops second** (user, 2026-11-26; ADR-0004). Bazzite is the system
  that is supported and tested (2.3). Of the others, the flagships Silverblue and Kinoite are to be supported once
  Fedora installs them from container images; any other image of the family is used with a warning, not refused
  (ADR-0037, M11). Until then they are an intention that shapes the code: what the target system can tell is asked of it (E.10), the ostree backend is used only in
  the modules named in E.10, and the code names Bazzite only where it means something (ADR-0007). Supporting one of
  them is decided apart, on signals of use; for a system booted from an ostree branch the path is Q26 (b).

### 2.2 Non-goals

- Bit-identical reproduction of the old system. Applications are reinstalled at current versions.
- Rolling back the OS image. That is `rpm-ostree rollback` / `bootc rollback`.
- Restoring across different images (for example Bazzite to Kinoite). The image name must match (section 7.3).
- Installing Bazzite itself, partitioning, or dual-boot setup. A restore starts on an already installed system. The development machine dual-boots Windows [host]; reinstalling next to Windows follows the Bazzite dual-boot guide and is outside the tool.
- Remote (ssh) targets, cloud targets, multiple simultaneous targets.
- Application-consistent snapshots. Snapshots are crash-consistent, which is the same guarantee as a power cut.
- Support for what an earlier build wrote or did (ADR-0124): while no system or backup disk that matters carries it, what the spec replaced is not read, migrated or kept; the unrecognised is refused with a line, not guessed (ADR-0096, `format` of `config.json`).

### 2.3 Supported configuration

atom-restore checks these before any command other than `list` and `restore path`, and refuses to continue if one fails:

| Check | How |
|---|---|
| ostree/bootc system | `/run/ostree-booted` exists |
| booted from a container image, not from an ostree branch (Q26) | `rpm-ostree status --json`: the booted deployment has a `container-image-reference` |
| root filesystem is btrfs with top-level subvolumes `home` and `var` | `btrfs subvolume list` on the pool |
| fstab mounts them by name | lines with `subvol=home` and `subvol=var` |
| pool top level (`subvolid=5`) is mounted at the configured path | `findmnt` |
| running as root | `os.geteuid()` |
| btrbk present and at least 0.32 | `btrbk --version` |

This layout has been the Fedora Atomic default for new btrfs installs since Fedora 36 [doc]. It is a default of the installer, not a guarantee of ostree, which is why it is checked.

### 2.4 Inclusion principle

| Category | Value | Weight | Recoverable elsewhere | Policy |
|---|---|---|---|---|
| Documents, dotfiles, `~/.var/app` | high | small | no | snapshot |
| Proton prefixes with saves (`steamapps/compatdata`) | high | medium | no | snapshot |
| Steam games, shader cache | low | very large | fully | nested subvolume, excluded |
| `~/.cache` | none | grows | fully | nested subvolume, excluded |
| VM disk images | case by case | very large, rewritten whole | varies | nested subvolume with no-CoW, excluded |
| Flatpak applications (`/var/lib/flatpak`) | low | ~9 GiB | almost fully | snapshot; restored from list, snapshot is the fallback |
| Container storage | depends on manual changes | medium | partly | snapshot; taken on request |
| Bluetooth pairings, fingerprints | medium | tiny | no | snapshot; restored when the identity of the backed-up computer is kept (7.4) |

---

## 3. Facts the design relies on

### 3.1 Layout

- Top-level subvolumes `root` (id 256), `home` (257), `var` (258); `/home` is a symlink to `var/home`; fstab mounts `home` at `/home` and `var` at `/var` by `subvol=` [host].
- `/etc` lives inside each ostree deployment in `root`. It cannot be a subvolume, because every deployment gets its own copy [doc].
- A snapshot does not descend into nested subvolumes; an empty directory appears in their place [doc].
- A mount holds a subvolume by id, so renaming a mounted subvolume does not disturb the running system; fstab resolves the name again at next boot [doc]. Exchanging two subvolume names atomically with `renameat2(RENAME_EXCHANGE)` while one is mounted: confirmed by T-swap in the VM, 2026-11-21, for `home` and `var` together; the next boot mounted the new subvolumes (E.20).

### 3.2 Semantics of `/var`

- There is exactly one `/var`, shared by all deployments. OS updates and rollbacks do not touch it [doc].
- Content shipped in the image under `/var` is copied only when `/var` is empty (ostree since 2024.3) [doc]. An existing `/var` is never updated from the image.
- The directory skeleton is recreated at every boot by `tmpfiles.d` (99 entries in `rpm-ostree-autovar.conf` here) [host]. A missing directory heals itself; missing content does not.
- `/var/lib/rpm` and `/var/lib/selinux` are symlinks to `/usr/share/rpm` and `/etc/selinux` [host]. The SELinux module store therefore travels with `/etc`.
- System users are defined in the image (`/usr/lib/passwd`, 54 entries; `/etc/passwd` has 2) [host]. Numeric ids of system users can differ between image versions, so files in `var` owned by system users may need remapping (section 7.5).

### 3.3 Where state lives

| State | Location | Subvolume |
|---|---|---|
| OS image, kernel arguments | ostree deployment, bootloader entries | `root` |
| System configuration, SELinux store, NetworkManager connections | `/etc` | `root` |
| User files, app settings, Flatpak overrides, rootless containers | `/var/home` | `home` |
| System Flatpak apps and runtimes | `/var/lib/flatpak` | `var` |
| Rootful containers | `/var/lib/containers` | `var` |
| Bluetooth, fingerprints, misc. service state | `/var/lib/*` | `var` |
| Locally installed tools (btrbk, atom-restore) | `/var/usrlocal` | `var` |

### 3.4 btrbk behaviour (0.32.7) [doc, source read]

- btrbk has no restore mechanism; restore is manual send/receive plus a writable snapshot.
- Incremental backups continue after a restore if the received read-only snapshot stays in the snapshot directory on both sides and the working subvolume is created with `btrfs subvolume snapshot`, never with `btrfs property set ro false`.
- When a configured target is unreachable, btrbk **skips local snapshot cleanup** for that subvolume. Since D9 btrbk runs only with the disk present, so this never applies (5.3); before D9 it was the reason for two configs.
- The retention of a subvolume section touches only the snapshots of its own `snapshot_name`, and two sections of the same subvolume may coexist if their `snapshot_name` differ [source read]. Candidates for an incremental parent are found by the `parent_uuid` relationship, not by name [source read], so a savepoint (5.9) is expected to be sent incrementally against the mirror snapshots; to be confirmed by T-savepoint.
- The latest snapshot common to source and target is always preserved when the target is reachable.

### 3.5 Other

- The builds of a Bazzite image are tagged `<tag>-<version>` (`stable-45.20261117.1`), and that tag names the same digest as the build had when it was booted [registry, 2026-11-26: `skopeo list-tags` and `skopeo inspect` of `bazzite-nvidia-open`; the oldest of 47 such tags, `stable-43.20260415`, about seven months old, still resolves, by its tag and by its digest; the booted `45.20261117.1` has the digest of `stable-45.20261117.1`]. The earlier note here ("about 90 days" [doc]) did not hold for tagged builds, and its source was not found again. How long a tag stays is the image's decision and not promised; a build whose tag is gone cannot be returned to by either. Rebase by the tag of the build is the path; the digest the backup recorded is the check that the tag still names that build (E.21, A3).
- `snapper` and `btrfs-assistant` ship in the image, `snbk` does not [host]. `ujust configure-snapshots` can enable snapper on `/var/home`; it must stay disabled to avoid two tools managing snapshots of the same subvolume.
- `compress=zstd:1` from fstab is not in effect on any mount, because the kernel command line has only `rootflags=subvol=root` [host]; known Fedora Atomic issue [doc].

---

## 4. Architecture

```
   udev: enrolled LUKS UUID appears, or its timer (`send_every`) finds it connected
                                   |
                            atom-restore send
          |                |                 |                        |
    unlock+mount        capture       btrbk run (mirror)          notify
                           |           + resume (savepoints)
                           |                 |
              /var/home/.atom-restore   <pool>/_btrbk_snap/ -> <disk>/bazzite_home, bazzite_var

   atom-restore savepoint create  ->  btrbk snapshot (savepoint)  ->  sent by the next send
```

### 4.1 Paths on the host

| Path | Content |
|---|---|
| `/usr/local/bin/atom-restore`, `/usr/local/bin/btrbk` | executables |
| `/etc/atom-restore/config.json` | settings, written by commands (section 5.1) |
| `/etc/atom-restore/btrbk.conf` | generated, never edited by hand (5.3) |
| `/etc/atom-restore/keys/<luks-uuid>.key` | key file, root 0400 |
| `/var/lib/atom-restore/state.json` | last results of `send`, `savepoint` and `check`, the savepoint labels |
| `<pool>/.atom-restore-restore/` | restore progress, the fresh-system reference of 7.6, markers of the subvolume exchanges; on the pool top level, so it is inside neither `home` nor `var` and stays visible from every version of them; root 0700 |
| `/var/home/.atom-restore/capture/` | capture bundle, root 0700, inside the `home` subvolume so it travels with every `home` snapshot |
| `/var/mnt/btr_pool` | pool top level, from fstab |
| `/run/atom-restore/target` | backup disk mount point, exists only during `send` |

### 4.2 Layout of the backup disk

```
LUKS2 (label atom-restore-backup)
└─ btrfs (label atom-restore-backup, mounted with compress=zstd:3,noatime)
   ├─ .atom-restore-target        marker: target id, creation date
   ├─ README.txt               restoring from this disk, reading it without the tool, what a restore does not bring back (E.22)
   ├─ atom-restore/               atom-restore, btrbk, config.json, unit templates, savepoints.json, differences.json (E.16),
   │                           manifest.sh and manifests/ (the check of home without the tool, E.22)
   ├─ bazzite_home/            home.<timestamp> (mirror), home-savepoint.<timestamp> ...
   └─ bazzite_var/             var.<timestamp>, var-savepoint.<timestamp> ...
```

`atom-restore/` and `README.txt` are refreshed at the end of every successful `send`.

### 4.3 Zones

The project has three zones with different aims, so a rule of one is not carried into another by default (ADR-0016;
a rule of the program had leaked into development, ADR-0013). Each zone's rules are written where it says; this table
is where they are told apart.

| Zone | What it is | Aim | Constraints | Checks |
|---|---|---|---|---|
| The program | `src/smartsnap/`, delivered as the one file `build/atom-restore` (E.10) | runs from the backup disk on a fresh system, with no network and nothing layered on the image | standard library only; a dependency only when it is pure Python, packed into the file by `tools/build.py`, supports Python 3.9, and its gain is named in a record of its own (ADR-0015; none is taken); a behaviour written instead of a dependency has its prior art: the record names the tools or libraries that do the same and what is taken from each, in a section `## Prior art` (none found is written as such), and the tests check that behaviour (ADR-0067; every decision record has the section, ADR-0077); Python 3.9 for the portable part (D8); no layered packages (2.1); the rules of section 8 and E.10 | the unit tests, `test_spec`, `test_architecture` (imports, Python 3.9, owners of commands), the VM tests, the drill |
| Development | `tests/`, `vmtests/`, `tools/`, the virtual environment `~/.venvs/smartsnap-dev` | find defects early, at a low cost in time and in writes to the host's SSD | the best tool for the task, in the virtual environment; not taking one needs a reason other than that it is a dependency, and the reason is written (ADR-0013); the unit tests and the hook run without the environment; no network in a run (E.15); no root on the host (CLAUDE.md) | the hook, the lint, `tools/measure.py`, the map of the layers and the tests of their completeness (E.15) |
| The formats on the backup disk | what is written to the disk and read later, by a newer version of the tool or by hand: the layout of 4.2, the marker, the capture bundle (E.2), the savepoint labels and `state.json` inside the snapshots | stays readable by every later version, and by a person without the tool (E.22) | a format number; a change only adds fields or takes a new number (E.2) | golden files read and written by the tests, the fuzzed readers and the inputs that once crashed them (E.15) |

**Formats** (ADR-0079): the project's own data is JSON, indented, keys sorted; text for a person only where one
reads (section 8, E.13, E.22). The program writes its files through one module, `store` (E.10, ADR-0084). A format
frozen on the backup disk keeps its bytes until its next number; every file names its number in the field `format`
(E.2, ADR-0087).

---

