Below is a complete step-by-step guide that reproduces the whole configured backup pipeline in Bazzite using btrbk without modifying the system image (ostree).

Solution architecture

• System image (root): stays immutable (the built-in rollback rpm-ostree rollback is responsible for it).
• User space (home): includes personal files, Flatpak programs and Distrobox/Kontainer containers.
• Double protection circuit: btrbk takes instant local snapshots on the internal SSD on a schedule (in the Btrfs root subvolid=5) and sends them incrementally to an external Btrfs drive.

Step 1. Installing btrbk and the mbuffer progress utility (without changing the OS image)

In Bazzite the /usr/local/bin directory is a mutable folder (/var/usrlocal/bin) that is preserved across system updates.
1. Installing btrbk:
Download the current release archive from the official site digint.ch or GitHub, unpack it and move the executable script to /usr/local/bin:bash
tar -xf ~/Downloads/btrbk-*.tar.* -C /tmp/
sudo cp /tmp/btrbk-*/btrbk /usr/local/bin/btrbk
sudo chmod +x /usr/local/bin/btrbk
sudo btrbk --version
Use code with caution.
2. Installing mbuffer (for the --progress flag and buffering to work):
Take a ready binary from any Distrobox container (Fedora or Ubuntu):bash
distrobox enter CONTAINER_NAME
# Inside the container (for Fedora):
sudo dnf install -y mbuffer
cp /usr/bin/mbuffer ~/mbuffer
exit
# On the Bazzite host:
sudo mv ~/mbuffer /usr/local/bin/mbuffer
Use code with caution.

Step 2. Mounting the Btrfs root (subvolid=5) and creating folders

For btrbk to be able to manage subvolumes at the same level as home (and to avoid recursion), the top level of the encrypted Btrfs partition (subvolid=5) has to be mounted.
1. Determining the UUID of the decrypted partition:bash
lsblk -f
Use code with caution.
(In your case this is the nvme0n1p6 partition with UUID b9b80d18-072c-45b0-b7c7-df942d5f3c1b, opened as /dev/mapper/luks-b9b80d18-072c-45b0-b7c7-df942d5f3c1b).
2. Creating the mount point and the directory for local snapshots:bash
sudo mkdir -p /var/mnt/btr_pool
sudo mount -o subvolid=5,compress=zstd:1 /dev/mapper/luks-b9b80d18-072c-45b0-b7c7-df942d5f3c1b /var/mnt/btr_pool
sudo mkdir -p /var/mnt/btr_pool/_btrbk_snap
Use code with caution.
3. Adding automatic mounting at PC boot to /etc/fstab:bash
echo "UUID=b9b80d18-072c-45b0-b7c7-df942d5f3c1b /var/mnt/btr_pool btrfs subvolid=5,compress=zstd:1,nofail 0 0" | sudo tee -a /etc/fstab
Use code with caution.

Step 3. Preparing the external Btrfs disk

1. Format the dedicated external partition as a Btrfs filesystem (with the label Backup).
2. When it is connected, the system will mount it at /run/media/pedro/Backup.
3. Create the target folder for snapshots inside it (it also serves as a marker that the disk is present):bash
sudo mkdir -p /run/media/pedro/Backup/bazzite_home
Use code with caution.

Step 4. Creating the configuration /etc/btrbk/btrbk.conf

Write the working configuration file that sets the snapshot retention policy on the internal SSD and on the external disk:
bash
sudo mkdir -p /etc/btrbk
sudo tee /etc/btrbk/btrbk.conf > /dev/null << 'EOF'
transaction_log            /var/log/btrbk.log
lockfile                   /var/lock/btrbk.lock

snapshot_create            always
incremental                yes

# Retention policy on the internal SSD (keep snapshots for 3 days)
snapshot_preserve_min      1d
snapshot_preserve          3d

# Retention policy on the external Backup disk (14 days and 4 weeks)
target_preserve_min        no
target_preserve            14d 4w

volume /var/mnt/btr_pool
  snapshot_dir             _btrbk_snap

  subvolume home
    target                 /run/media/pedro/Backup/bazzite_home
EOF
Use code with caution.

Step 5. Check and first run

1. Test "dry" run (without writing to disk):bash
sudo btrbk -n run
Use code with caution.
2. Real run with progress display:bash
sudo btrbk --progress run
Use code with caution.
3. Viewing the list of all created snapshots:bash
sudo btrbk list
Use code with caution.

Step 6. Setting up an automatic schedule (systemd timer)

Create a service and a timer for a daily background run (with the Persistent=true parameter, so that a backup missed while the PC was off is performed after the next power-on):
1. Service file /etc/systemd/system/btrbk.service:bash
sudo tee /etc/systemd/system/btrbk.service > /dev/null << 'EOF'
[Unit]
Description=btrbk backup
Documentation=man:btrbk(1)

[Service]
Type=oneshot
ExecStart=/usr/local/bin/btrbk run
EOF
Use code with caution.
2. Timer file /etc/systemd/system/btrbk.timer:bash
sudo tee /etc/systemd/system/btrbk.timer > /dev/null << 'EOF'
[Unit]
Description=Daily btrbk backup

[Timer]
OnCalendar=daily
AccuracySec=10min
Persistent=true

[Install]
WantedBy=timers.target
EOF
Use code with caution.
3. Activating the timer:bash
sudo systemctl daemon-reload
sudo systemctl enable --now btrbk.timer
systemctl status btrbk.timer
Use code with caution.

Step 7. Mandatory safeguard for LUKS and the partition table (performed once)

To rule out complete loss of access to the encrypted data if the beginning of the partition is damaged (for example, by a partitioning failure caused by Windows), save the LUKS header and the partition table to a separate USB stick:
bash
sudo cryptsetup luksHeaderBackup /dev/nvme0n1p6 --header-backup-file /path/to/usb-stick/luks-header.img
sudo sfdisk -d /dev/nvme0n1 > /path/to/usb-stick/partitions-backup.txt
Use code with caution.
If you have time, answer a few questions
• Are all steps of the guide clear enough to reproduce?Rollback details are missing
The text is too long
The guide is complete and clear
• What should be covered next time?The procedure for rolling back to a snapshot
Backing up the LUKS header
Running on USB connection
Nothing needed for now
