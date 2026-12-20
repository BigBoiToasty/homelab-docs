# Incident log

Everything that has gone wrong, newest first: what it looked like, why it happened, how it was fixed, and how to spot it if it comes back. Finished tasks are in the roadmap's [Done list](../roadmap/ROADMAP.md#-done).

**Status:** ✅ fixed · 🟡 open or being watched

---

### 2026-12-13 · hddpool DEGRADED, unnoticed for 4 days 🔴
- **Symptom:** found 2026-12-17 while testing the monitor page: Prometheus has `node_zfs_zpool_state{zpool="hddpool",state="degraded"} = 1` since 2026-12-13 02:29. hddpool (raidz1: photo originals, media, VM backups, Terraria/Minecraft backups, model archive) has no redundancy left.
- **Cause (confirmed 2026-12-17 by `zpool status -v`):** the monthly scrub (Sun 2026-12-13, finished 02:06, repaired 1M, 0 data errors) hit 33 read errors on `sdj`, and ZFS faulted it ("too many errors"). `errors: No known data errors`. Metrics first: `sdj`, the disk with rising pending sectors since 2026-10-06. From 01:30 all three hddpool disks (`sdh`, `sdi`, `sdj`) were busy; `sdj` stayed at 100 % busy after the other two finished, and the pool went degraded right after. The host didn't reboot and the kernel still lists `sdj`, which fits ZFS faulting it for errors.
- **Not caught by alerts:** `homelab-alerts.py` only watched the VM. **Fix 2026-12-17:** it now reads every host pool's state from Prometheus and posts 🔴 when one isn't online (and "healthy again" when it recovers).
- **What's safe:** Immich originals have a nightly copy on fastpool (`/mnt/photo-copy`); app dumps are on the boot disk; game worlds live on fastpool.
- **False "healthy again" (fixed 2026-12-19):** the alert only looked at `ONLINE`, so it announced the pool healthy while it was still rebuilding. It now also checks rebuilds, disk errors and SMART.
- **2026-12-19:** after a host reboot ZFS took the disk back and resilvered (209 GB, 0 errors), so the pool reads ONLINE, with 1 checksum error on that disk. The reboot also changed the letters: the old `sdj` is now `sdd`, and `sdh`/`sdi` are now `sdb`/`sdc`, so match disks by serial. The disk is still due to be retired (33 read errors in the scrub, 1 pending and 1 uncorrectable sector).
- **Next:** check `smartctl -a /dev/sdj`, note its serial (`ls -l /dev/disk/by-id | grep sdj`), replace the faulted disk (`zpool replace`), let it resilver, then scrub. Avoid heavy writes and scrubs until the replacement is in.

### 2026-12-02 to 12-11 · Nightly VM 100 backup stopped ✅
- **Symptom:** the 05:00 vzdump to `hddpool-backups` failed with "Disk quota exceeded"; no new backup from 2026-12-02 to 12-11 (the dataset's used space didn't change on those nights; earlier sessions noted failures from ~11/30).
- **Fix:** the owner fixed it on 2026-12-11 (during the UPS install outage).
- **Verified 2026-12-17 from host metrics:** every night since 2026-12-12 the oldest backup is pruned and a new ~58 GB one is written (keep-last 7); the dataset sits around 500 of its 600 GiB quota.
- **Lesson:** check the dataset's used space around 05:00 (Prometheus, `mountpoint="/hddpool/backups"`) before calling the backup broken or fixed.

### 2026-12-03 · Cleanup deleted the wildcard certificate ✅
- **Symptom:** none for 6 days. Found 2026-12-09 while adding a site: `/etc/letsencrypt/live` didn't exist on the VM or inside `nginx-proxy`. Sites kept working only because nginx had the certificate in memory; certbot ran twice a day and logged "No renewals were attempted".
- **Cause:** the 2026-12-03 VM cleanup purged leftover (`rc`) packages, including the apt `certbot` removed in October. Its purge script asks before deleting live certificates, but the purge ran with `DEBIAN_FRONTEND=noninteractive`, which answered the question with the default and deleted `/etc/letsencrypt` and `/var/log/letsencrypt`, which the snap certbot also uses: certificate, renewal config, Cloudflare credentials and deploy hook all went. The docs already said "never `apt purge certbot`"; the cleanup didn't check them. The folder was recreated empty the next morning, so `nginx-proxy`'s bind mount still pointed at the deleted one.
- **Impact if not found:** the next nginx restart or VM reboot would have taken every tailnet site down; otherwise they'd all have broken when the certificate expired (2027-02-21). Public sites (Cloudflare Tunnel) were not affected.
- **Fix (2026-12-10):** new Cloudflare API token in `/root/.secrets/cloudflare.ini` (outside `/etc/letsencrypt`); re-issued the wildcard with `--deploy-hook 'docker exec nginx-proxy nginx -s reload'`; tested the config in a throwaway container, then restarted `nginx-proxy` to reattach the mount; `certbot renew --dry-run` passes.
- **So it can't happen silently again:** `homelab-alerts` now checks the certificate file, its renewal config, expiry (< 20 days) and that nginx serves the same certificate as the file on disk; apt is pinned so it can never install `certbot` again (`/etc/apt/preferences.d/no-apt-certbot`); cleanups follow the rules in [maintenance](maintenance.md#cleanup-rules).
- **If it comes back:** `ls /etc/letsencrypt/live/*/`, `docker exec nginx-proxy ls /etc/letsencrypt/live/`, `certbot renew --dry-run`.

### 2026-12-02 · Wolf streamed with the CPU encoder after the driver downgrade ✅
- **Symptom:** after the 615 → 610.57.04 downgrade and reboot, the first test stream got no video (Moonlight: `No video received from host`) and Wolf's log said `Using h264 encoder: x264`.
- **Cause:** the driver volume was rebuilt and Wolf started before the reboot, so the 610 libraries ran against the still-loaded 615 kernel module (`cuInit ... CUDA_ERROR_SYSTEM_DRIVER_MISMATCH`). GStreamer cached the NVIDIA plugin as broken in `/root/.cache/gstreamer-1.0/` inside the Wolf container and didn't retry it after the reboot or on `docker restart`.
- **Fix (same day):** deleted that registry file and restarted Wolf; it picked `nvcodec` again. The rebuild steps in [game streaming](../services/game-streaming.md) now include the check.
- **If it comes back:** `docker logs wolf | grep 'Using h264'` should say `nvcodec`.

### 2026-11-23 · VNC open on the public IPv6 address ✅
- **Symptom:** the audit showed `x11vnc` listening on `[::]:5900` with no password. A test from the VM to its own public IPv6 address got a VNC greeting (`RFB 003.008`). LAN IPv4 on 5900 is refused.
- **Cause:** screen 2's `x11vnc` (started 2026-11-07 by `agent-chrome`, `-rfbport 5901 -listen <tailnet-ip> -noipv6`) still opens an IPv6 listener on the default port 5900. It shows that Chrome's screen.
- **Fix (same day):** `agent-chrome` now starts x11vnc with `-rfbportv6 -1`, and only the VNC unit was restarted (Chrome kept running). Port 5900 is closed; screen 2 still works on 5901 and noVNC on 3011. Whether it was reachable from outside depended on the router's IPv6 firewall, which wasn't checked.
- **If it comes back:** `ss -tlnp | grep 590`; nothing should listen on `[::]` or `0.0.0.0`.

### 2026-11-23 · Terraria restarts itself all day 🟡
- **Symptom:** `terraria` has restarted 791 times since it was created; 30–70 times a day since at least 2026-11-16 (Docker log: `restarting container ... exitCode=0`). The log shows no crash and no "Saving before exit", so progress since the last autosave is lost each time, and players are dropped.
- **Cause:** not found yet. Exit code 0 means the server quits on its own rather than crashing. Suspects: its console reading end-of-input, or the TCP checks from Uptime-Kuma / Playit.
- **Not caught by alerts:** the container is back up within seconds, so neither Uptime-Kuma nor `homelab-alerts` see it down.
- **Then:** stopped 2026-11-23 and silenced. **2026-12-03:** started again on 1.4.6.2 (the old image couldn't host new clients), silence removed, cause still unknown. If the restart count climbs, stop it again.
- **If it comes back:** `docker inspect terraria -f '{{.RestartCount}}'` and `journalctl -u docker | grep 'restarting container' | grep -c terraria`.

### 2026-11-04 · Host NIC froze, everything lost internet 🟡
- **Symptom:** from about 22:45 the VM had no internet: Tailscale lost its relays and control server ("no route to host"), remote access died, and every container lost DNS (the VM resolves through Tailscale's `100.100.100.100`). The router and the internet were fine; the desktop on its own cable worked the whole time. The VM could still reach the Proxmox host over the internal bridge.
- **Cause:** the host's onboard Intel NIC (`nic0`, `e1000e`) hit the known `Detected Hardware Unit Hang` bug. Its transmit side jammed with the link still up, so nothing noticed or recovered: `nic0` sent 0 bytes/s from 22:52 to 00:36 while receive drops climbed. A brief internet blip at 02:25 the same day may have been an early sign.
- **Fix:** the owner rebooted the host at about 00:35, which reset the NIC. On 2026-11-05 the offloads that trigger the hang were turned off (`ethtool -K nic0 tso off gso off gro off`, made permanent with a `post-up` line; see [host page](../architecture/host-and-vm.md#proxmox-host)). There is no free PCIe slot for a second NIC.
- **Being watched:** whether it hangs again with offloads off. After the next host reboot, check the offloads are still off.
- **If it comes back:** on the host, `journalctl -k | grep -i "hardware unit hang"` and `ethtool -k nic0 | grep -E "tcp-segmentation|generic-(segmentation|receive)"`. In Prometheus, `rate(node_network_transmit_bytes_total{job="pve-host",device="nic0"}[5m])` drops to 0. Rebooting the host (or `ip link set nic0 down && ip link set nic0 up` from the Proxmox console) clears it.

### 2026-10-26 · HDD `sdj` pending sectors rose again 🟡
- **Symptom:** SMART on hddpool member `sdj`: `Current_Pending_Sector` 2, `Offline_Uncorrectable` 1 (new), at 5202 power-on hours. Overall health PASSED, 0 reallocated, 0 CRC errors. `zpool status` clean; the last scrub (2026-09-27, 3 min 39 s) found 0 errors, but a scrub reads only blocks that hold data.
- **History:** 2 pending after the [2026-10-06 outage](#2026-10-06--power-outage-), long self-test passed on 10-07, 1 pending on 10-11. The rule set then was "replace if pending rises"; it has.
- **Why it matters:** hddpool is raidz1, so `sdj` failing leaves the VM data disk (Immich photos, media) and the VM backups with no redundancy, and a rebuild has to read every sector of the other two disks.
- **Next:** replace it while the pool is healthy: `zpool replace hddpool sdj /dev/disk/by-id/<new-disk>`, then `zpool status` until the resilver finishes.
- **If it comes back:** `smartctl -a /dev/sdj | grep -iE "pending|uncorrectable|reallocated"` on the host.

### 2026-10-13 · Uptime-Kuma empty since the September data-path reset ✅
- **Symptom:** 0 monitors, 0 notifications, a fresh login.
- **Cause:** the 2026-09-08 data-path change (same as Vaultwarden). The container pointed at an empty `/docker/media/uptime-kuma`; the old data stayed in `/root/docker/media/uptime-kuma`.
- **Fix:** restored the old `kuma.db`, kept the new login, removed the dead Nginx Proxy Manager monitor, and added the Discord alert and 14 monitors. Kuma is now in the nightly dumps. Every other pre-reset folder was checked: nothing else was lost.
- **If it comes back:** `sqlite3 /docker/media/uptime-kuma/kuma.db "select count(*) from monitor"`.

### 2026-10-13 · Vaultwarden extension "failed to fetch" ✅
- **Cause:** the extension still used the old Tailscale Serve address (`<vm>.<tailnet>.ts.net`), which no longer exists.
- **Fix:** set its server URL to `https://vaultwarden.example.com`. Do the same on any other client that shows the error.

### 2026-10-10 · Second power outage 🟡
- **Symptom:** the VM's last log entries are from 2026-10-10 about 07:30; it was back at 2026-10-11 01:07. The 04:00 nightly jobs did not run in between.
- **Cause:** power cut; there is no UPS. The 32 GB RAM upgrade was installed while it was off.
- **Checked (2026-10-11):** VM booted normally (UUID fstab fix held); 39 of 40 containers healthy, no failed units; data disks mounted clean; `immich_postgres` recovered automatically; Ollama 100% on GPU. Host: 31 GiB, all 4 DIMMs seen; all drives `PASSED`; `zpool status -x` healthy. `/dev/sdj` pending sectors went from 2 to 1, reallocated still 0. The M.2 SSD (now `/dev/sdg`, names shift between boots) is still at 77 CRC errors.
- **Not caused by the outage:** Gluetun is `unhealthy`: the WireGuard tunnel to Mullvad receives 0 bytes; its last logged public IP is from 2026-09-27. Likely the Mullvad account's time or key; see [disaster recovery](disaster-recovery.md). qBittorrent is offline behind the kill switch, nothing leaks.
- **If it comes back:** same checks as the 2026-10-06 entry below.

### 2026-10-06 · Power outage 🟡
- **Symptom:** the house lost power at about 23:43; the Proxmox host and the desktop turned off instantly. Everything came back on its own when power returned; the VM was up at 00:05.
- **Cause:** power cut; there is no UPS.
- **Checked (2026-10-07):** on the VM, all 40 containers were healthy with no failed units; `/mnt/tank` and `/mnt/photo-copy` replayed their ext4 journals and came up clean with 0 errors; `immich_postgres` logged `not properly shut down; automatic recovery` and recovered; no container logged corruption; Ollama 100% on GPU. On the host, all 14 drives `PASSED` SMART and `zpool status -x` said all pools are healthy. M.2 SSD `/dev/sda` still has 77 CRC errors (same as [2026-10-04](#2026-10-04--m2-ssd-connection-errors-)).
- **Being watched:** `/dev/sdj` has 2 `Current_Pending_Sector` (the two drives of the same model have 0). The long self-test on 2026-10-07 read the whole disk with `Completed without error`; reallocated stayed 0 but pending stayed 2. Most likely two writes interrupted by the power cut: they clear when the sectors are rewritten. Replace the drive if pending rises or `Reallocated_Sector_Ct` goes above 0.
- **If it comes back:** `journalctl -b -1 -n 5` on the VM shows when it lost power; `docker logs immich_postgres 2>&1 | grep -i recovery`; `dumpe2fs -h /dev/sdX | grep -i state` on each data disk; on the host, `for d in /dev/sd? /dev/nvme?n1; do echo "== $d"; smartctl -H -A $d | grep -iE "result|Reallocated_Sector|Pending|Offline_Uncorrect|CRC_Error"; done; zpool status -x`.

### 2026-10-05 · VM stuck in Emergency Mode after reboot ✅
- **Symptom:** after the 09:01 reboot into kernel 6.1.0-53, the VM was off the tailnet all day; the noVNC console showed the emergency shell. Back up at 23:24 after a reboot from the console.
- **Cause:** the VM named its disks in a different order on that boot (system disk `sdb`, photo disk `sda`). `/etc/fstab` mounted `/mnt/tank` by the name `/dev/sdb` with no `nofail`, so the mount failed (`already mounted or mount point busy`) and boot stopped in Emergency Mode before the network came up. No data was affected.
- **Fix (2026-10-06):** the `/mnt/tank` line in `/etc/fstab` now uses the disk's UUID and `nofail`, like the root and photo-copy disks. Old file kept at `/etc/fstab.bak-2026-10-05`.
- **If it comes back:** `journalctl -b -1 | grep -iE "emergency|Failed to mount"`; every fstab data-disk line should use `UUID=` and `nofail`.

### 2026-10-04 · Two Playit agents fighting ✅
- **Symptom:** random disconnects on the game servers; the agent logged `timeout waiting for register response`, `failed to authenticate`, `control session expired; reconnecting`.
- **Cause:** the host `playit.service` and the `playit` container used the same secret, so Playit saw one agent logging in from two places.
- **Fix:** host service disabled (`systemctl disable --now playit`); only the container runs.
- **If it comes back:** `systemctl is-active playit` must say `inactive`.

### 2026-10-04 · M.2 SSD connection errors 🟡
- **Symptom:** SMART on the host's 256 GB M.2 SATA SSD: 77 `UDMA_CRC_Error_Count`, and 2241 power cycles in 2031 power-on hours. No bad sectors; ZFS reports no errors.
- **Cause:** most likely a loose connection in the M.2 slot.
- **Fix:** reseat planned ([roadmap](../roadmap/ROADMAP.md)).
- **If it comes back:** `smartctl -a /dev/sda | grep -iE "crc|power_cycle"` on the host; rising numbers after reseating mean replace the drive.

### 2026-10-03 · VM ran out of memory, Tailscale down ✅
- **Symptom:** tailnet unreachable from ~19:30; the Proxmox console login hung; the VM had to be shut down from Proxmox at 22:50.
- **Cause:** RAM and all 8 GB of swap full. Ollama's `llama-server` prompt cache (~5.5 GB, default limit 8 GiB), 27 leftover Playwright Chrome processes (~2 GB) and 3 old Claude sessions. `tailscaled` hung (`panic: ipnlocal: watchdog timeout`), and the Tailscale watchdog restarted it 46 times without effect. Claude Code's npm auto-update ran during it, failed, and had to be reinstalled.
- **Fix:** Ollama cache capped (`LLAMA_ARG_CACHE_RAM=1024`, container 3 GiB); `tailscaled` and `sshd` got reserved memory and OOM protection; the watchdog skips restarts when memory is low.
- **If it comes back:** `tail /var/log/tailscale-watchdog.log` (shows free RAM/swap at each failure); `journalctl -b -1 -k | grep -i "killed process"` shows what the kernel killed before the last reboot.

### 2026-10-03 · `cloudflared` fails once at boot ✅ (harmless)
- **Symptom:** `Failed to start cloudflared.service` right after boot (`network is unreachable`).
- **Cause:** it starts before the network is up.
- **Fix:** none needed; systemd restarts it 5 s later and it stays up.

### 2026-09-30 · Kernel killed Ollama ✅
- **Symptom:** `Out of memory: Killed process ... (llama-server)`, ~3.3 GB RAM + 3.5 GB swap.
- **Cause:** the same prompt cache as 2026-10-03 (an early warning).
- **Fix:** see 2026-10-03.

### 2026-09-27 · First VM backup froze the VM ✅
- **Symptom:** during the first vzdump (~03:40), CPU steal up to 78 %, load ~84; the host had to be powered off.
- **Cause:** with the VM at 12 GB and the GPU passed through, the host had too little RAM left for ZFS and vzdump.
- **Fix:** VM RAM 12 → 11 GB; host ZFS write buffer and swappiness tuned; vzdump limited to 50 MiB/s and one compression thread. The retry the same day ran 2 h 51 min with the VM never pausing.
- **Notes:** progress is in `journalctl -fu <unit>`, not `/var/log/vzdump/qemu-100.log`; after an interrupted run check `zfs list -t all | grep fleece` for a leftover fleecing image; run `systemd-run ... vzdump` and `journalctl -fu` as separate commands.

### 2026-09-26 · GPU containers wouldn't start ✅
- **Symptom:** Ollama and Jellyfin `Exited (255)`: `could not select device driver "nvidia"`.
- **Cause:** `apt purge ... libnvidia-*` also matched `libnvidia-container1` and removed the NVIDIA Container Toolkit.
- **Fix:** `apt install nvidia-container-toolkit`, `nvidia-ctk runtime configure --runtime=docker`, `systemctl restart docker`.
- **If it comes back:** never purge NVIDIA packages with a wildcard.

### Until 2026-09-26 · Ollama ran on the CPU ✅
- **Symptom:** one request took ~5 minutes; `library=cpu` in `docker logs ollama`.
- **Cause:** NVIDIA driver 535 was too old for Ollama.
- **Fix:** driver 615 from NVIDIA's apt repo; ~63 tokens/s on the GPU.

### 2026-09-23 to 09-25 · VM out of memory and stalling ✅
- **Symptom:** swap 7.9 / 8 GB, the VM stalled under load; the 09-23 boot had OOM kills and CPU stall warnings.
- **Cause:** Immich uncapped, and Ollama doing inference on the CPU.
- **Fix:** Immich capped (server 4 GiB, ML 2 GiB), Ollama moved to the GPU.

### 2026-09-25 · VNC open without a password ✅
- **Symptom:** `x11vnc -nopw` and noVNC listened on all interfaces, including public IPv6.
- **Fix:** bound to the Tailscale IP only (`/usr/local/bin/vnc-tailscale.sh`).

### 2026-09-24 · Minecraft generated a new world ✅
- **Symptom:** players joined a different map.
- **Cause:** the server files were moved into `/srv/games/minecraft/data/`, but `world/` stayed one level up, so Minecraft made a new world. `mc-backup` still read the parent folder, so nothing looked broken.
- **Fix (2026-09-26):** the original world was copied into `data/world`; `mc-backup` now reads `data/`. Safety copies: `/mnt/tank/backups/minecraft-restore-2026-09-26/`.
- **If it comes back:** when moving a game server's folder, stop it, copy the whole folder, change the server's and the backup's paths together, and check the log says it loads the existing world.

### 2026-09-24 · Terraria backup stopped ✅
- **Symptom:** no new archives in `/mnt/tank/backups/terraria`.
- **Cause:** the cron still archived `/mnt/tank/terraria`, which no longer existed.
- **Fix:** cron `-C` changed to `/srv/games/terraria`.

### ~2026-09-19 · n8n Gmail workflow stopped sending notifications ✅
- **Symptom:** Gmail credential error `refresh token expired`.
- **Cause:** the Google OAuth app was in *Testing* mode, which expires tokens every 7 days.
- **Fix:** reconnected 2026-09-26; app published to production 2026-10-04.

### 2026-09-12 to 09-14 · Stirling-PDF kept running out of memory ✅
- **Symptom:** 33 Java heap dumps (~248 MB each, 7.6 GB) in `/mnt/tank/stirling-pdf/extraConfigs/heap_dumps`.
- **Cause:** the default ~256 MiB Java heap was too small for some jobs.
- **Fix:** dumps cleared; heap dumps turned off (`JAVA_CUSTOM_OPTS=-XX:-HeapDumpOnOutOfMemoryError`, 2026-10-04). If crashes return, raise the heap (`-Xmx512m`).

### 2026-09-08 · Vaultwarden and the media apps "reset" 🟡
- **Symptom:** Vaultwarden showed 0 accounts; clients kept working only from their offline cache and couldn't save. Sonarr, Radarr, Jellyfin, Prowlarr, Kavita and LazyLibrarian came up with fresh settings. Vaultwarden also had no working HTTPS name.
- **Cause:** the stacks were recreated with their data path changed from `/root/docker/media/config/<app>` to `/docker/media/config/<app>`, new empty folders.
- **Fix:** Vaultwarden's real vault copied back on 2026-09-25 (backups in `/root/vaultwarden-backup-20260925-1737/`), HTTPS site added, sign-ups turned off. The media apps' old settings are still in `/root/docker/media/config/` (open, see [media.md](../services/media.md#settings-restored-2026-10-12)).
- **If it comes back:** before changing a container's data folder, follow [maintenance → Changing a container's data folder](maintenance.md#changing-a-containers-data-folder).
