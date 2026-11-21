### E.19 VM harness (M4)

`tools/vm.py` (standard library only, no root) with the QEMU image of `tools/vm/Containerfile`; level 2 of 9.1. The host needs podman, ssh and `/dev/kvm`, nothing else.

**Where things are.** Disk images live in the VM directory, `$SMARTSNAP_VM_DIR`, default `~/VMs/smartsnap`. `~/VMs` is an excluded no-CoW subvolume (5.7, `smartsnap exclude add ~/VMs --nocow`), separate from `~/NoBackup`. The ISO stays where it is (`~/NoBackup`) and is mounted read-only into the container.

**Container.** Fedora 43 with `qemu-system-x86-core`, `qemu-img`, `edk2-ovmf` and `qemu-device-display-virtio-vga` (without it `-vga virtio` fails: "Virtio VGA not available"). Run rootless with `--userns=keep-id` (images belong to the user), `--security-opt label=disable` (the images are in the home directory), `--device /dev/kvm`, `--network host` (the ssh and VNC ports bind to 127.0.0.1 on the host). Machine `q35`, KVM, 4 CPUs, 4 GiB, UEFI without Secure Boot (`OVMF_CODE_4M.qcow2`; Secure Boot is not covered, 9.2), virtio disks with serials `smartsnap-system` and `smartsnap-backup`, virtio VGA on VNC, a QMP socket per VM.

**Image flavour.** The base image is installed from the same ISO the development machine came from, `bazzite-nvidia-open-stable-live-amd64.iso` (44.20261012.0): its live system reaches the KDE desktop on virtio VGA in under a minute (checked 2026-11-21), so a separate non-nvidia ISO is not needed, and 7.1 ("the same image flavour") holds for backups made on the host as well as in the VM.

**Base image, once, by hand.** `vm.py install --iso <iso>` creates `base.qcow2` (64 GiB) and `base-vars.qcow2` (the UEFI variables, which hold the boot entry the installer writes) and boots the ISO with the empty disk first in boot order; the person installs over VNC: whole disk, encryption on with the passphrase `smartsnap-vm`, user `tester` with password `tester` (constants of `vm.py`; a test VM, not secrets). After the installer, the VM reboots from the disk; the person logs in once, waits for the first-boot setup, and shuts down. `vm.py seal` makes both files read-only. Nothing else is done to the guest: the base image is what a person restoring would start from (7.1).

**The guest is not changed to make it testable.** Everything the harness needs reaches the guest as systemd credentials in SMBIOS type 11 (`-smbios type=11,value=io.systemd.credential.binary:<name>=<base64>`), read anew at every boot and stored nowhere on its disks except root's `authorized_keys`:

| Credential | Effect | Checked |
|---|---|---|
| `ssh.listen` = `0.0.0.0:22` | `systemd-ssh-generator` creates `sshd-extra.socket` on that address (besides the vsock and unix sockets it always creates in a VM); `sshd.service` stays disabled, so `/etc` is untouched | live ISO, 2026-11-21: ssh as root 42 s after start |
| `ssh.authorized_keys.root` | tmpfiles write `/root/.ssh/authorized_keys` (in `var`, as `/root` is `/var/roothome`) | same |
| `cryptsetup.passphrase` | `systemd-cryptsetup` (systemd 259 knows the name) unlocks the system disk without a prompt | **[test]** on the base image; if the initrd does not pass it on, the fallback is typing the passphrase with QMP `send-key` |

The host forwards `127.0.0.1:<port>` (default 2222) to the guest's port 22; the harness logs in as root with its own key (`<vm dir>/id_ed25519`), `StrictHostKeyChecking=no` and no known-hosts file, because every overlay regenerates host keys that the base does not have.

**A test run.** `VM(name)` creates `<name>.qcow2` as an overlay on the base, a copy of the UEFI variables and an empty backup disk (48 GiB), boots, waits for ssh (600 s); leaving the `with` block powers off over ssh (`podman rm -f` after 120 s) and deletes the overlay. On a boot timeout the harness saves a screenshot into the run's log directory (QMP `screendump`) and names the directory. The QMP socket is reached through `/proc/self/fd/<dirfd>/<name>.qmp`, because the absolute path of the VM directory can exceed the 108 bytes of a unix socket address (found with the scratchpad path).

**Logs** (user, 2026-11-21: in the VM directory, not in the project, so that they are in neither git nor the backups). Every boot gets `<vm dir>/logs/<name>-<YYYYmmddTHHMMSS>/`, which stays after the overlay is discarded; logs needed for longer go into a note as text, like the host runs of E.16 and E.18.

| File | Source |
|---|---|
| `journal.log` | the guest's journald forwards every entry live (credential `journal.forward_to_socket` = `vsock:2:<20000 + ssh port>`, QEMU `vhost-vsock-pci` with the ssh port as guest CID); a `journal-listen` process of `vm.py` receives the export format on `AF_VSOCK` and writes one line per entry. It lasts until power-off, so it also shows a boot that hangs or a shutdown that does not finish |
| `journalctl.txt`, `failed-units.txt`, `systemd-analyze.txt`, `dmesg.txt` | collected over ssh just before power-off (`journalctl -b`, `systemctl --failed`, `systemd-analyze` with `critical-chain` and `blame`, `dmesg`) |
| `screen-<HHMMSS>.png` | `vm.py screenshot`, and automatically on a boot timeout |

**The initrd is not in `journal.log`** (checked on the live ISO, 2026-11-21): the vsock transport module is not in the initrd and is loaded from the real root at 4.5 s, so forwarding starts after the switch. `journalctl.txt` holds the initrd completely, because journald keeps its entries across the switch. For a boot that hangs inside the initrd (the LUKS prompt) the screenshot is the only view; once the passphrase is typed by hand or with `send-key`, `journalctl.txt` explains the hang.

**M4 is done when** `vm.py noop` passes: an overlay boots unattended, `id -u` over ssh prints 0, `journal.log` is not empty, the VM powers off and the overlay is removed. The same run prints `lsblk` and `btrfs subvolume list`, which answers Q8.
