### E.14 `disk enroll` and `disk list` (M2, step 6)

Module `disk.py`. `enroll` is the only command that formats anything (D6). Profile "changes". Two halves: a plan made without touching the disk, and, after the confirmation, the execution.

**Plan (`plan_enroll`, read-only; this is all that `--dry-run` runs).** `lsblk -J -b` on the device (a failure there means "not a block device"). Refused, all reasons listed together: anything on it is mounted; it is open as an encrypted device; it is, or is part of, what the running system stands on (the sources of the pool, `/`, `/boot` and `/var`, followed down through `lsblk -s` to their disks); it is already an enrolled disk (by LUKS UUID); the name is already used. The output shows the device, its size and model, what is on it (every partition with type, size, filesystem, label, UUID), the commands that will run, and that all of it will be destroyed. **Deviation from 5.2:** "used space" is not shown; an unmounted filesystem has none to read without mounting it, and the command never mounts what it has not made.

**Confirmation.** The person types the phrase `<size> <model>` (for example `931.5 GiB WDC WD10EZEX-00`; the model is the disk's, taken from the ancestors of a partition; a loop device has none and needs the size only). Any other input, none at all, or end of input is a refusal (exit 4, nothing changed). There is no `--yes` and no option that answers for the person (a test checks that the parser rejects it). Piping the phrase on stdin works: that is typing it.

**Passphrase.** Asked twice on a terminal, or read from `--passphrase-file` (for tests and scripts): the file must not be readable by group or others, a single trailing newline is dropped. At least 8 characters. It is asked **after** the confirmation and before anything is changed. It reaches cryptsetup only through stdin (`--key-file=-`), never in a command line (test: no argv contains it).

**Execution** (`execute_enroll`), each step checked, cleanup in `finally`:

1. `cryptsetup luksFormat --type luks2 --label smartsnap-backup --batch-mode --key-file=- <device>` (passphrase on stdin). Slot 0.
2. `cryptsetup luksUUID`; the name is `--name` or `disk-` and the first 8 characters of this UUID (known only now).
3. A key file of 64 random bytes: `/etc/smartsnap/keys/<luks-uuid>.key`, mode 0400 in a 0700 directory, written atomically. `cryptsetup luksAddKey --key-file=- <device> <keyfile>`: slot 1.
4. `cryptsetup open --key-file <keyfile> <device> smartsnap-enroll`: opened with the key file, so slot 1 is proved to work. A mapping of that name that already exists stops the command before formatting.
5. `mkfs.btrfs -q -L smartsnap-backup /dev/mapper/smartsnap-enroll`; mounted at `/run/smartsnap/enroll` with `compress=zstd:3,noatime`.
6. On it: `smartsnap/`, `bazzite_home/`, `bazzite_var/`, the marker `.smartsnap-target` (JSON: `format`, `tool`, `target_id` = `luks_uuid`, `btrfs_uuid`, `name`, `hostname`, `created`) and `README.txt` (how to open and read the disk without the tool).
7. `[[target]]` appended to `config.toml` through `config_edit.edit_config` (validated, atomic); the udev rule written again from the new configuration; `udevadm control --reload`.
8. Always: `umount`, then `cryptsetup close`, only what was mounted or opened. A cleanup that fails is logged and never hides the real error.

**What a failure says.** Every failure after the first change adds `State: ...` to the message: after `luksFormat`, that the disk is a LUKS container, not set up (with the key file path once it exists); after the layout, the exact `[[target]]` block to add to `config.toml` by hand; after the configuration was written, that the disk is recorded and `smartsnap install` writes the missing udev rule. A failure before the first change has no `State:` line, because nothing happened (test). `disk adopt` (a new system recognising a formatted disk) is still a stub; the instructions do not depend on it.

**Closing summary** tells the person to store a copy of the LUKS header off the machine (`luksHeaderBackup`), that the key file is lost with this machine's disk and the passphrase is what opens the backup disk on a new system, and that plugging the disk in again (or `smartsnap send`) makes the first backup.

**`disk list`** (profile "reads"): each enrolled disk with its LUKS UUID, whether a block device with that UUID is connected (and as what), the last successful backup and the free space after it (both from `state.json`, by the disk's own entry).

**`disk remove <name>`** (profile "changes", 5.2, decided 2026-11-22): the name of `disk list` or the LUKS UUID (any case); an unknown one names the enrolled disks (exit 3). The command prints what goes and what stays, then reads the disk's name typed on a terminal (no terminal, or another text: exit 4, nothing changed; `--dry-run` asks nothing). Then, in this order: the table out of `config.toml` (`config_edit.remove_target_from_config`), the udev rule written from the new configuration and `udevadm control --reload`, the key file deleted, the entry out of `state.json`. No command reaches any disk. Tests: `test_disk.RemoveTests`, `test_config_edit.RemoveTargetTests`.

**Tests:** `test_disk.py` (53): the plan and every refusal, the dry run, the confirmation, the passphrase, the order and shape of every command, where the secret goes, the key file, the layout and marker, the configuration and rule, cleanup order, each failure stage. The fake runner now reports the end of stderr in the error of a failed command, as the real one does (three tests had not been seeing the text of the failure). **Not covered by unit tests, checked by `tools/loop-test.sh`** (`sudo tools/loop-test.sh`, a throw-away loop device, no real disk): that cryptsetup, mkfs.btrfs and mount accept these arguments; the two key slots; that both the passphrase and the key file open the disk; the label; the marker on the real filesystem; that the device is left closed and unmounted; the refusal to enroll the same disk twice. Status: written, **not yet run on the host**.

