# Host & VM

> The physical Proxmox server and the one Debian VM that runs everything. Proxmox-side facts are checked on the host (the audit script only sees the VM).

## The layers

```mermaid
flowchart TB
    HW["Physical server<br/>10 × 960 GB SAS SSD · 3 × 1 TB HDD · 256 GB M.2 boot SSD · RTX 2060 SUPER"]
    PVE["Proxmox VE 9.2<br/>ZFS: fastpool (SSD) · hddpool (HDD)"]
    VM["VM 100 'debian-docker'<br/>Debian 12 · 8 vCPU · 22 GB RAM · GPU passed through"]
    DK["Docker: every service, in Compose projects"]
    HW --> PVE --> VM --> DK
```

One VM runs all the Docker containers, rather than one VM or LXC per service. That's a common, sensible homelab design: one OS to patch, one Docker to manage, one GPU owner. The trade-off is that the VM is a single point of failure, which makes VM-level backups important (see the [roadmap](../roadmap/ROADMAP.md)).

> **Read-only access from the VM (since 2026-12-17):** key `~/.ssh/pve_readonly` (alias `pve-ro`) is pinned in the host's `/root/.ssh/authorized_keys` with `restrict,command="/usr/local/bin/homelab-ro",from="<VM LAN IP>,<VM tailnet IP>"`. `homelab-ro` allows only read commands (`zpool-status`, `zfs-list`, `qm-config`, `storage-cfg`, `jobs-cfg`, `backups`, `smart`, `tasks`, …; `ssh pve-ro help` lists them) and refuses everything else, with no shell or forwarding. Every change on the host is typed by the owner. Remove that line to revoke.

## Proxmox host

| Item | Value |
|---|---|
| Proxmox VE | 9.2.x (pve-manager 9.2.4 on 2026-09-16) |
| ZFS `fastpool` | SSD pool, 8.72 TB, **raidz2 of 10 SSDs** (survives any 2 disk failures; members listed by `wwn-` ID). Datasets: `appdata`, `photos`, `vms`, and VM 100's boot disk |
| ZFS `hddpool` | HDD pool, **~1.76 TB usable**. **raidz1 of the 3 WD HDDs** `sdh`/`sdi`/`sdj` (survives 1 disk failure; members listed by `sdX` names, not stable IDs). Holds `vm-100-disk-0`, the VM's 1.5 TB data disk. Datasets `backups` and `media` exist but are empty |
| Drives (host `lsblk` 2026-10-04, `zpool status` 2026-10-26) | 1 × 256 GB M.2 **SATA** SSD (the Proxmox system drive, confirmed by the owner; not NVMe, not in either pool), 10 × 960 GB SAS SSDs (Samsung PM863-class and SanDisk) forming fastpool, 3 × 1 TB WD HDDs forming hddpool |
| M.2 SSD health | SMART passes, but 77 connection (CRC) errors; reseat planned |
| HDD `sdj` health | SMART passes, but 2 pending sectors and 1 offline uncorrectable at 5202 h (2026-10-26); up from 1 on 10-11, so due for replacement ([incident](../runbooks/incident-log.md#2026-10-26--hdd-sdj-pending-sectors-rose-again-)) |
| Network | Onboard Intel NIC `nic0` (driver `e1000e`), bridged as `vmbr0`; the only NIC and there is no free PCIe slot for another. TSO/GSO/GRO offloads off since 2026-11-05 to stop "Hardware Unit Hang" freezes: `post-up /usr/sbin/ethtool -K nic0 tso off gso off gro off` under `iface nic0` in `/etc/network/interfaces` ([incident](../runbooks/incident-log.md#2026-11-04--host-nic-froze-everything-lost-internet-)) |
| GPU | NVIDIA RTX 2060 SUPER 8 GB, PCIe passthrough to VM 100 (`vfio-pci` on the host) |
| Metrics | `prometheus-node-exporter` (Debian package) on port 9100 since 2026-10-25: CPU temperatures, ZFS pool state, host disks and systemd units; scraped by Prometheus on the VM as job `pve-host` ([management](../services/management.md)) |
| UPS | APC BX1500M (900 W) on USB, installed 2026-12-11. NUT on the host (standalone) shuts the host down on low battery; that shutdown was only tested in a container, not on the real server. `upsc $(upsc -l)` shows its state; readings go to the [monitor page](../services/management.md) |
| Backup jobs | VM 100 nightly at 05:00 to `hddpool-backups`, boot disk only (see [below](#vm-100-backup)). The photo-copy disk (`scsi2`) and the games disk (`scsi3`) have *Backup* unchecked |

Host RAM: 32 GB (4 × 8 GB DDR4) since 2026-10-10. VM 22 GB since 2026-10-11 (was 11), leaving ~10 GB for Proxmox, the ZFS read cache (ARC, Proxmox default cap 10 %) and the nightly backup. With the GPU passed through, all of the VM's RAM is locked on the host at all times; it can't be lent back.

### VM 100 backup

| | Value |
|---|---|
| Storage | `hddpool-backups` (dir at `/hddpool/backups`, 600 GiB); files in `/hddpool/backups/dump/` |
| Job | nightly 05:00, VM 100, snapshot mode, zstd, `--bwlimit 51200` (50 MiB/s), `--performance max-workers=1`, keep-last 7 |
| Disks included | boot disk (`fastpool/vm-100-disk-1`, 502 GB) only. The 1.5 TB data disk on hddpool is **not** in the backup |
| Fleecing | temporary image on `fastpool` during the run |
| First good run | 2026-09-27 13:30 → 16:21 (2 h 51 min), 46 GB archive, task `OK`, `zstd -t` passed |
| Before it | trim runs at 04:30 (VM `fstrim.timer`) so the backup skips deleted blocks |

```bash
pvesh create /cluster/backup --schedule 05:00 --vmid 100 --storage hddpool-backups --mode snapshot --compress zstd --bwlimit 51200 --performance max-workers=1 --prune-backups keep-last=7 --enabled 1
```

The first attempt froze the VM; what fixed it is in the [incident log](../runbooks/incident-log.md).

## VM 100 `debian-docker`

| Item | Value |
|---|---|
| OS | Debian 12 (bookworm), kernel 6.1.0-53 |
| Machine | QEMU q35, KVM |
| CPU | 8 vCPU (all host threads), type `host` (shows as i3-12100, AVX2 available). 8 since 2026-10-11 |
| RAM | 22 GB (22528 MB) since 2026-10-11, ballooning off, plus an 8 GB swapfile (empty after boot) |
| Disks | `scsi0` boot 502 GB, `scsi1` data 1.5 TB (`/mnt/tank`), `scsi2` photo copy 150 GB, `scsi3` games 300 GiB. Details below |
| GPU | RTX 2060 SUPER, NVIDIA driver 615.71.09 (open kernel module) + container toolkit 1.20.1. Used by Ollama and Jellyfin |
| QEMU guest agent | **On** in Proxmox and in the VM (2026-09-26) |

### Core services on the VM

| Service | State | What it does |
|---|---|---|
| `docker` / `containerd` | running | Runs all containers |
| `cloudflared` | running | Cloudflare Tunnel: publishes the portfolio, Mush and the Supabase API |
| `tailscaled` | running | Private network access to everything. Reserved memory + OOM protection since 2026-10-03 |
| `ssh` | running | Remote login (root + password allowed; see security). Reserved memory + OOM protection since 2026-10-03 |
| `cron` | running | Terraria backup (04:00), Immich photo copy (04:10), app database dumps (04:40), Tailscale watchdog and portfolio auto-update every 5 min |
| `snap.certbot.renew.timer` | waiting | Certificate renewal (snap certbot; apt copy removed 2026-10-04). A deploy hook reloads `nginx-proxy` after each renewal |
| `playit` | **disabled** (2026-10-04) | Old host copy of the Playit agent; the `playit` container is the only agent now |
| `qemu-guest-agent` | running | Lets Proxmox freeze the disks for consistent backups |
| `smbd` | running | Samba file shares ([services](../services/README.md#file-sharing-samba)) |
| `game-mode-auto` | running | Frees the GPU while a game streams ([game streaming](../services/game-streaming.md#game-mode-automatic)) |
| `game-mode-idle.timer` | every 5 min | Stops a Wolf lobby left with nobody connected for 30 min ([game streaming](../services/game-streaming.md#game-mode-automatic)) |
| `nginx` (host) | disabled | Old; replaced by the `nginx-proxy` container |
| `avahi-daemon`, `rpcbind` | running | Not needed; can be disabled |

### Host-native programs

Besides Docker, the VM runs two virtual browser screens, both reachable only over Tailscale and both **not** started at boot:

| Screen | Chain | Used by | Start |
|---|---|---|---|
| 1 | Xvfb `:99` → x11vnc :5900 → noVNC :3010 | Hermes and Playwright sessions; Hermes and its browser share a 6 GB memory cap (`hermes-vnc`) | start Xvfb, then `/usr/local/bin/vnc-tailscale.sh [start\|stop\|status]` |
| 2 | Xvfb `:98` → x11vnc :5901 → noVNC :3011, Chrome remote debugging on `127.0.0.1:9222` | a second Chrome (runs as a normal user, no memory cap) | `agent-chrome start` |

- **Claude Code** is installed with npm (`/usr/lib/node_modules/@anthropic-ai/claude-code`); settings and memory are in `~/.claude`. Each open session uses ~250–350 MB, and sessions that used Playwright can leave Chrome processes behind: close old sessions you're not using ([2026-10-03 incident](../runbooks/incident-log.md)).
- Chrome needs a large `/dev/shm`; one busy tab can reach 1+ GiB.

## Disks and storage

```mermaid
flowchart LR
    subgraph PVE["Proxmox"]
        A["scsi0: vm-100-disk-1 (502 GB)<br/>on fastpool, in the VM backup"]
        B["scsi1: vm-100-disk-0 (1.5 TB)<br/>on hddpool (HDD)"]
        P["scsi2: photo-copy disk (150 GB)<br/>on fastpool, not in the VM backup"]
        G["scsi3: games disk (300 GiB)<br/>on fastpool, not in the VM backup"]
    end
    subgraph VM["VM 100"]
        SDA["boot disk → /"]
        SDA --> R1["/var/lib/docker: images, containers, volumes"]
        SDA --> R2["/docker/appdata, /docker/media: service configs"]
        SDA --> R3["/srv/games: Minecraft, Terraria"]
        SDA --> R4["~/docker/supabase-service/volumes, ~/docker/immich/postgres: databases"]
        SDA --> R5["/swapfile 8 GB"]
        SDB["data disk → /mnt/tank"]
        SDB --> T1["immich/ (photo library)"]
        SDB --> T2["backups/ (Minecraft + Terraria)"]
        SDB --> T3["transfer/ (Samba drop area)"]
        SDB --> T4["media/ (empty library), stirling-pdf/"]
        SDC["photo-copy disk → /mnt/photo-copy"]
        SDC --> U1["immich/ (nightly copy) + deleted/ (kept 30 days)"]
        SDD["games disk → /srv/steam"]
        SDD --> V1["Wolf config, Steam library, non-Steam games"]
    end
    A --> SDA
    B --> SDB
    P --> SDC
    G --> SDD
```

Inside the VM the `sdX` names change between boots, so fstab mounts every disk by UUID with `nofail` ([incident 2026-10-05](../runbooks/incident-log.md#2026-10-05--vm-stuck-in-emergency-mode-after-reboot-)). The `scsiN` slot in Proxmox is the stable name.

- **Boot disk (`scsi0`, 502 GB, ~26 % used):** OS, Docker, all databases, app configs, game worlds, swap.
- **Data disk (`scsi1`, 1.5 TB, ext4 with `discard`, `/mnt/tank`):** a virtual disk on **hddpool** (the HDDs). Holds bulk files: Immich photos, Stirling data, media, the in-VM game backups and the Samba `transfer` share.
- **Photo-copy disk (`scsi2`, 150 GB, ext4 with `discard`, `/mnt/photo-copy`):** a virtual disk on **fastpool** (the SSDs) that holds only the nightly copy of the Immich photos ([nightly photo copy](../runbooks/maintenance.md#nightly-immich-photo-copy)). Its *Backup* box is unchecked in Proxmox, so the nightly VM backup doesn't grow by 48 GB.
- **Games disk (`scsi3`, 300 GiB, ext4 with `discard`, SSD emulation, `/srv/steam`):** a virtual disk on **fastpool** (`scsi3`) for streamed games, Steam and Wolf's state ([game streaming](../services/game-streaming.md)). *Backup* unchecked: everything on it can be re-downloaded or re-paired.
- **Not attached as datasets:** `hddpool/media`, `hddpool/backups`, `fastpool/photos`, `fastpool/appdata`. Media and backups already live on the HDDs through the data disk. There are no ZFS/NFS mounts inside the VM. `/mnt/media` and `/mnt/photos` are empty folders on the boot disk, prepared but never used.

Which path belongs to which app: [services/README.md → Where data lives](../services/README.md#where-data-lives).

**Swappiness:** `vm.swappiness = 10` in the VM since 2026-10-19 (`/etc/sysctl.d/99-swappiness.conf`). The default 60 parked ~5 GB of idle pages in the 8 GB swap even with RAM free.
