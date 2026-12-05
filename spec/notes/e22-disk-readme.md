### E.22 README on the backup disk (M6)

Decided 2026-11-23 (user): the user documentation waits until the architecture settles (10, M6), the README on the disk does not, because it is read when the machine and its repository are lost. The repository lives in `home`, which is inside the backup; the README is the one text that is on the disk itself.

**Who reads it, and when.** The disk is LUKS (D5), so the README can be read only after the disk was opened: on a fresh installation in the file manager, which asks for the passphrase and mounts the disk at `/run/media/<user>/atom-restore-backup` (its btrfs label), or by hand on another Linux. So it begins with the one command that restores the system from that state (7.1, E.21), then how to read a file without the tool, then what is on the disk.

**What it names.** The image the system boots, as the capture of the same `send` read it (`capture.Bundle`): that is the system to install (M11, 10.3: named by the image, so the text holds for every image, flagship or not; A2 refuses another image, 7.3). `disk enroll` takes no capture and names none ("a system booted from a container image", "the same image as the old system"); the first `send` replaces its text. The user from `config.toml`, the name of the disk and its LUKS UUID (`/dev/disk/by-uuid/<luks-uuid>`, which does not change between machines, where `/dev/sdX` does), the directories of the layout (4.2) and what `target_keep` keeps (5.3). Nothing secret: the passphrase is never in it.

**The check without the tool** (Q29, ADR-0088). The section `CHECK A COPY OF home WITHOUT THE TOOL` gives the commands that compare a copy of `home` with the manifest of its savepoint: `atom-restore/manifest.sh` is `home_manifest.RECIPE`, the same bytes the program ran at the savepoint (`find`, `sha256sum`, `getfattr`, each sorted with `LC_ALL=C`; the format is its first line, `## atom-restore manifest 1`, and its golden file is in `tests/fixtures/disk-format-2/atom-restore/`), and `atom-restore/manifests/` holds one manifest per savepoint of `home` that the disk has; `send` puts both (`send.put_manifests`) and removes the manifest of a savepoint the disk no longer has. `var` and `/etc` are not in it: they are merges by design (7.5, 7.6).

**Written by** `disk enroll` (5.2) and by every `send`, before the copy of the tool (E.16, step 6), so a disk always carries the text of the version of the tool that is on it. It is `target.readme_text`; the code is authoritative for the exact text and `test_spec.py` compares the rendering below with it (the configuration `user = "pedro"`, defaults otherwise, the disk `disk-0b7f3c2e`, written by a `send` whose newest `home` snapshot on the disk is `home.20261123T0845`, on the recorded image `ghcr.io/ublue-os/bazzite-nvidia-open`):

`README.txt`:

```
This is the atom-restore backup disk "disk-0b7f3c2e" of user pedro on a system with the image ghcr.io/ublue-os/bazzite-nvidia-open.
It is encrypted (LUKS2): its passphrase opens it. Keep a copy of its LUKS header somewhere else:
    sudo cryptsetup luksHeaderBackup /dev/disk/by-uuid/0b7f3c2e-5a41-4d8e-9c6b-2f1e8a7d4c93 --header-backup-file <file>

RESTORE THE WHOLE SYSTEM ONTO A FRESH INSTALLATION

1. Install the same system, with disk encryption, and a user named pedro. It has to boot
   the same image, ghcr.io/ublue-os/bazzite-nvidia-open: the restore refuses another one.
2. Open this disk in the file manager (it asks for the passphrase), then run in a terminal:

    sudo python3 /run/media/$USER/atom-restore-backup/atom-restore/atom-restore restore system --device /dev/disk/by-uuid/0b7f3c2e-5a41-4d8e-9c6b-2f1e8a7d4c93 --reboot

   (If the file manager shows the disk under another name, put that name in the path.) It shows each
   plan and asks before it changes anything; it reboots by itself when it needs to (once or twice), and
   after each reboot and login a terminal opens with the same command and asks for the passphrase. Nothing
   is deleted: what it replaces is kept as home.before-restore.<time> and var.before-restore.<time>.
   Without --reboot it asks before each reboot.

READ A FILE WITHOUT THE TOOL

The snapshots are plain read-only directory trees, one per backup; list them, then copy out what you need
(here from home.20261123T0845, the newest when this text was written):
    ls /run/media/$USER/atom-restore-backup/bazzite_home/
    cp -a /run/media/$USER/atom-restore-backup/bazzite_home/home.20261123T0845/pedro/Documents/file .
On another Linux, open the disk by hand (read-only, so the backup stays as it is):
    sudo cryptsetup open --readonly /dev/disk/by-uuid/0b7f3c2e-5a41-4d8e-9c6b-2f1e8a7d4c93 atom-restore-backup
    sudo mount -o ro /dev/mapper/atom-restore-backup /mnt
With the tool, which needs only Python 3.9 or newer and btrfs:
    python3 /mnt/atom-restore/atom-restore list --backup-root /mnt
    python3 /mnt/atom-restore/atom-restore restore path <path> --date <date> --backup-root /mnt --to <dir>

CHECK A COPY OF home WITHOUT THE TOOL

Each savepoint has a list of every file of its home, made on the old system from the snapshot by standard
tools only: atom-restore/manifests/, made by atom-restore/manifest.sh, which says how. Make the same list of a copy
and compare; no output means the copy is the same in every byte, owner, mode, attribute and label:
    cd /run/media/$USER/atom-restore-backup
    sudo sh atom-restore/manifest.sh bazzite_home/home-savepoint.<time> > /tmp/copy.txt
    diff atom-restore/manifests/home-savepoint.<time>.txt /tmp/copy.txt
After a restore from a savepoint, the copy that came back is /var/mnt/btr_pool/_btrbk_snap/home-savepoint.<time>
on the new system: put that path in the second line. The lists cover home only: /var and /etc are joined
with the new system's own by design (below).

WORK ON THIS DISK BY HAND

On the machine that backs up to it, first keep the backups from starting by themselves (a backup already
running goes on: let it end):
    sudo touch /run/atom-restore.hands-off
When done:
    sudo rm /run/atom-restore.hands-off
(or restart the computer).

WHAT IS ON THIS DISK

    bazzite_home/home.<time>             /var/home: the newest, and the earlier ones target_keep = "1d" keeps
    bazzite_home/home-savepoint.<time>   savepoints: kept until `atom-restore savepoint remove`
    bazzite_var/var.<time>               /var, the same way
    bazzite_var/var-savepoint.<time>
    atom-restore/                        the tool, btrbk, the configuration of the machine, the list of differences
    atom-restore/manifests/              the list of the files of each savepoint of home (above)
    .atom-restore-target                 which disk this is (JSON)
    README.txt                           this text

<time> is the local time of the snapshot: 20261123T0845 is 23 November 2026, 08:45. The tool, its
configuration and this text are refreshed by every backup.

WHAT A RESTORE DOES NOT BRING BACK

As the last backup found it, with the sizes on the old system then and the reason of each
(the same as data: atom-restore/differences.json).

excluded by you (exclude add):
  2.1 GiB  /var/home/pedro/.cache
subvolumes of other programs: a snapshot does not hold them:
  4.0 KiB  /var/lib/machines
/var: the new system's own is kept:
  410 MiB  caches and temporary files (cache, tmp)
           nothing in them is the person's
  3.0 MiB  the state of systemd (lib/systemd)
           it belongs to this installation
  1.0 MiB  the state of the image's updater (lib/rpm-ostree, lib/rpm-ostree-countme)
           it describes the deployments of this installation
  512 KiB  the record of the installation (log/anaconda, roothome/anaconda-ks.cfg)
           the installer's log and answers of the new installation
   12 KiB  the pairings of this computer's hardware (lib/bluetooth, lib/fprint, lib/boltd); the backup's if you keep its identity
           Bluetooth pairings, fingerprints and Thunderbolt devices belong to its adapters and readers
  8.0 KiB  network leases (lib/NetworkManager/*.lease)
           the DHCP server gives new ones
  4.0 KiB  the identity of the network (lib/NetworkManager/secret_key); the backup's if you keep its identity
           it derives this computer's stable addresses
  4.0 KiB  the drift of the clock (lib/chrony/drift); the backup's if you keep its identity
           it is measured on this computer's clock
  4.0 KiB  the checksum of authselect (lib/authselect)
           it checks the files authselect wrote into /etc, which follow the image
           links into the image and /etc (lib/rpm, lib/selinux)
           symlinks to /usr/share/rpm and /etc/selinux (3.2)
           another subvolume (home)
           the mount point of the subvolume home, restored by phase B
           the home of the login screen (lib/plasmalogin)
           the login screen writes it itself
/etc: the new system's own is kept:
  accounts (passwd, group, shadow, and 10 more)
    merged by name, not copied: the image's accounts keep the numbers of this system
  install- or machine-bound (fstab, crypttab, resolv.conf, and 10 more)
    they name this installation or its hardware, or the system generates them
  image bookkeeping (bazzite, bazzite/*)
    restored, they would misreport the installed image
  policy store (selinux/targeted, selinux/targeted/*)
    the compiled SELinux policy of the image
  runtime state tied to numeric ids (systemd/system.control, systemd/system.control/*)
    runtime state of systemd that names numeric ids
  atom-restore's own generated files (atom-restore/*.conf, systemd/system/atom-restore-*, systemd/system/*/atom-restore-*, and 2 more)
    step C4 writes them again, with the binary they start and the new key
  compiled from the image (udev/hwdb.bin, dconf/db/distro)
    compiled from files of the image; the new image's own is the current one
  the subscriptions of the print server (cups/subscriptions.conf, cups/subscriptions.conf.O)
    the print server writes them for the sessions of this installation
  the identity of the computer (machine-id, hostname, ssh/ssh_host_*); the backup's if you keep its identity
    they name this computer to the journal, the network and ssh clients
  written by both systems (any file that both systems changed)
    the new system wrote its own; the person can take the backup's
  the defaults of the image (any file the old system did not change)
    the old system did not change them; the new image brings its own version
  changed by the new system only (any file only the new system changed)
    the restore writes what the old system changed and removes nothing
kernel arguments: the new system's own are kept:
  the arguments of this installation (root, ostree, rd.luks.uuid, and 7 more)
    they name the disks, the deployment and the boot files of this installation
```

**What a restore does not bring back** (M13, 10.5 step 4, ADR-0070). The last section is the list of differences of the capture that the same `send` took (`differences.lines` with the reasons, E.23): read when the machine is lost, it is where the person learns that an excluded directory or `var/lib/machines` is not on the disk, and how large it was. `send` copies the list as data to `atom-restore/differences.json` beside it. `disk enroll` has none and says that the first backup writes it. The rendering above has one exclusion, one subvolume of another program and sizes made up for it (`tests/test_spec.py`).

**The example of copying a file names a real snapshot** (the drill, M6, 2026-11-23: the person read `home.<time>` as a pattern to fill in and typed `home.<18:43>`): `send` puts in the name of the newest mirror snapshot of `home` on the disk (`send.newest_mirror`), with an `ls` of the directory before it; `disk enroll`, on an empty disk, keeps `home.<time>` and says to put the name of one of the listed directories in its place.

**Order of the text**: the first screen is the task of the person who reads it (restore the system); every command is complete and can be copied; reading by hand opens the disk read-only, so a mistake cannot change the only backup of a lost machine.
