### E.22 README on the backup disk (M6)

Decided 2026-11-23 (user): the user documentation waits until the architecture settles (10, M6), the README on the disk does not, because it is read when the machine and its repository are lost. The repository lives in `home`, which is inside the backup; the README is the one text that is on the disk itself.

**Who reads it, and when.** The disk is LUKS (D5), so the README can be read only after the disk was opened: on a fresh installation in the file manager, which asks for the passphrase and mounts the disk at `/run/media/<user>/smartsnap-backup` (its btrfs label), or by hand on another Linux. So it begins with the one command that restores the system from that state (7.1, E.21), then how to read a file without the tool, then what is on the disk.

**What it names.** The image the system boots, as the capture of the same `send` read it (`capture.Bundle`): that is the system to install (M11, 10.3: named by the image, so the text holds for every image, flagship or not; A2 refuses another image, 7.3). `disk enroll` takes no capture and names none ("a system booted from a container image", "the same image as the old system"); the first `send` replaces its text. The user from `config.toml`, the name of the disk and its LUKS UUID (`/dev/disk/by-uuid/<luks-uuid>`, which does not change between machines, where `/dev/sdX` does), the directories of the layout (4.2) and what `target_keep` keeps (5.3). Nothing secret: the passphrase is never in it.

**Written by** `disk enroll` (5.2) and by every `send`, before the copy of the tool (E.16, step 6), so a disk always carries the text of the version of the tool that is on it. It is `target.readme_text`; the code is authoritative for the exact text and `test_spec.py` compares the rendering below with it (the configuration `user = "pedro"`, defaults otherwise, the disk `disk-0b7f3c2e`, written by a `send` whose newest `home` snapshot on the disk is `home.20261123T0845`, on the recorded image `ghcr.io/ublue-os/bazzite-nvidia-open`):

`README.txt`:

```
This is the smartsnap backup disk "disk-0b7f3c2e" of user pedro on a system with the image ghcr.io/ublue-os/bazzite-nvidia-open.
It is encrypted (LUKS2): its passphrase opens it. Keep a copy of its LUKS header somewhere else:
    sudo cryptsetup luksHeaderBackup /dev/disk/by-uuid/0b7f3c2e-5a41-4d8e-9c6b-2f1e8a7d4c93 --header-backup-file <file>

RESTORE THE WHOLE SYSTEM ONTO A FRESH INSTALLATION

1. Install the same system, with disk encryption, and a user named pedro. It has to boot
   the same image, ghcr.io/ublue-os/bazzite-nvidia-open: the restore refuses another one.
2. Open this disk in the file manager (it asks for the passphrase), then run in a terminal:

    sudo python3 /run/media/$USER/smartsnap-backup/smartsnap/smartsnap restore system --device /dev/disk/by-uuid/0b7f3c2e-5a41-4d8e-9c6b-2f1e8a7d4c93 --reboot

   (If the file manager shows the disk under another name, put that name in the path.) It shows each
   plan and asks before it changes anything; it reboots by itself when it needs to (once or twice), and
   after each reboot and login a terminal opens with the same command and asks for the passphrase. Nothing
   is deleted: what it replaces is kept as home.before-restore.<time> and var.before-restore.<time>.
   Without --reboot it asks before each reboot.

READ A FILE WITHOUT THE TOOL

The snapshots are plain read-only directory trees, one per backup; list them, then copy out what you need
(here from home.20261123T0845, the newest when this text was written):
    ls /run/media/$USER/smartsnap-backup/bazzite_home/
    cp -a /run/media/$USER/smartsnap-backup/bazzite_home/home.20261123T0845/pedro/Documents/file .
On another Linux, open the disk by hand (read-only, so the backup stays as it is):
    sudo cryptsetup open --readonly /dev/disk/by-uuid/0b7f3c2e-5a41-4d8e-9c6b-2f1e8a7d4c93 smartsnap-backup
    sudo mount -o ro /dev/mapper/smartsnap-backup /mnt
With the tool, which needs only Python 3.9 or newer and btrfs:
    python3 /mnt/smartsnap/smartsnap list --backup-root /mnt
    python3 /mnt/smartsnap/smartsnap restore path <path> --date <date> --backup-root /mnt --to <dir>

WHAT IS ON THIS DISK

    bazzite_home/home.<time>             /var/home: the newest, and the earlier ones target_keep = "1d" keeps
    bazzite_home/home-savepoint.<time>   savepoints: kept until `smartsnap savepoint remove`
    bazzite_var/var.<time>               /var, the same way
    bazzite_var/var-savepoint.<time>
    smartsnap/                           the tool, btrbk and the configuration of the machine
    .smartsnap-target                    which disk this is (JSON)
    README.txt                           this text

<time> is the local time of the snapshot: 20261123T0845 is 23 November 2026, 08:45. The tool, its
configuration and this text are refreshed by every backup.
```

**The example of copying a file names a real snapshot** (the drill, M6, 2026-11-23: the person read `home.<time>` as a pattern to fill in and typed `home.<18:43>`): `send` puts in the name of the newest mirror snapshot of `home` on the disk (`send.newest_mirror`), with an `ls` of the directory before it; `disk enroll`, on an empty disk, keeps `home.<time>` and says to put the name of one of the listed directories in its place.

**Order of the text**: the first screen is the task of the person who reads it (restore the system); every command is complete and can be copied; reading by hand opens the disk read-only, so a mistake cannot change the only backup of a lost machine.
