# Roadmap

> Planned work, tech debt and wishlist for the homelab. Last updated 2026-12-11.
> Each task says **why** it matters and links to where the details live. Tick the box when done and move the line to [Done](#-done). Problems and their fixes are in the [incident log](../runbooks/incident-log.md).

**Legend:** 🟠 urgent (risk of losing data) · 🟡 soon · ⚪ someday · ✅ done

---

## 🟠 Short-term / immediate

Things that can lose data or are one-line fixes.

- [ ] **Check the router blocks inbound IPv6**: everything published on `[::]` depends on it. → [finding 10](../architecture/networking-and-security.md#62-findings-and-recommended-fixes)
- [ ] **Terraria:** running again on 1.4.6.2 (2026-12-03); un-pause its Kuma monitor, and check `docker inspect terraria -f '{{.RestartCount}}'` stays low. → [incident log](../runbooks/incident-log.md)
- [ ] **Patch the Proxmox host** (UI: node → Updates → Upgrade, reboot when convenient).
- [ ] 🔴 **Retire hddpool's failing disk** (faulted 2026-12-13; back ONLINE after the 2026-12-19 reboot, still not trusted; [incident](../runbooks/incident-log.md)). ⚠️ Disk letters changed in that reboot: `sdj` below is now `sdd`, `sdh`/`sdi` are now `sdb`/`sdc`; go by serial. **Plan decided 2026-12-17 ($0, no drive bought): live data on the SSDs, copies on an HDD mirror.** Host access: **read-only SSH key, installed 2026-12-17** (`ssh pve-ro <command>` from the VM; see [host-and-vm](../architecture/host-and-vm.md)). Facts from the host 2026-12-17: ZFS 2.4.3 (raidz expansion supported), fastpool 5 % used, 7 backups present (11-29, then 12-12…12-17), `sdj` long self-test passed at 6454 h (still retire it: faulted under load). The owner checks the host key fingerprint in the Proxmox shell (`ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`); Claude writes a forced-command script for the host, like `desktop-ctl`, that allows only read-only commands (`zpool status/list`, `zfs list/version`, `qm config 100`, `storage.cfg`/`jobs.cfg`, `smartctl`, `ls /dev/disk/by-id`, vzdump logs) and refuses the rest; the owner reviews it before it goes on the host. Every changing command in the steps below is prepared and explained by Claude and **typed by the owner**; Claude checks the result through the read-only key before the next step. `zpool destroy` is always typed by the owner. Every step has a check that must pass before the next; nothing is destroyed until its replacement is proven.
  - **Target:** fastpool (raidz2, 10 SSDs) holds everything live; a new `backuppool` = **mirror of `sdh` + `sdi`** (~0.93 TB, survives 1 disk) holds copies only: nightly VM backups (~400–500 GB at keep-last 7), the photo copy, game/app backup copies. `sdj` retired. The `transfer` share is a drop folder and stays unbacked-up on purpose (owner, 2026-12-17).
  - **0. Before anything:** `zfs version` (note it); photo copy and VM backup both fresh (verify-homelab `backups`, plus the 05:00 used-space jump on `/hddpool/backups`); ~~test-restore the newest VM backup~~ **done 2026-12-17, passed** ([disaster-recovery §5.2](../runbooks/disaster-recovery.md#52-validation-procedures-run-quarterly-record-results)); list everything that points at hddpool (`/etc/pve/storage.cfg`, `jobs.cfg`, `qm config 100`, host mounts, cron).
  - **1. Move VM 100's data disk** `scsi1` (zvol `hddpool/vm-100-disk-0`, 317 GB used of 1.46 TB). Note: fastpool is `sparse 0`, so the moved zvol reserves the full 1.5 TB; afterwards `zfs set refreservation=none` on it, as was done on hddpool. Also drop the leftover `unused0: fastpool:vm-100-disk-0` (1 MB). Move (`/mnt/tank`, ~360 GB used) to fastpool: `qm disk move 100 scsi1 fastpool` **without** deleting the source. Check: VM sees `/mnt/tank` with the same file count/size, Immich/Samba/Terraria backups work, `verify-homelab.sh` all PASS. Only then remove the old copy (`unused0`). Rollback until then: re-attach the old disk.
  - **2. Copy the VM backups** off hddpool to a temporary fastpool dataset; check: sha256 of every `vzdump-*` file matches the original.
  - **3. Last check before the point of no return:** nothing in step 0's list still points at hddpool; the temporary backup copies verified. Pause the 05:00 backup job. Then `zpool destroy hddpool` and pull `sdj` (match its serial from `ls -l /dev/disk/by-id | grep -w sdj` to the drive label).
  - **4. Create the mirror by stable ID**, never `sdX`: `zpool create backuppool mirror /dev/disk/by-id/<sdh-id> /dev/disk/by-id/<sdi-id>` (IDs from `ls -l /dev/disk/by-id | grep -wE "sdh|sdi"`, the `ata-WDC_…` entries); a `backups` dataset with a quota. Check: `zpool status` ONLINE, both disks.
  - **5. Move copies onto it:** add it as Proxmox backup storage, copy the backups back (sha256 again), point the 05:00 job at it and re-enable; move the photo-copy disk `scsi2` there (`qm disk move`, keep source until checked). Run one backup by hand. Check: backup lands, photo copy runs OK, verify-homelab all PASS.
  - **6. Finish:** delete the temporary copies; `zpool scrub backuppool`; update everything that names `hddpool` (`make-dashboards.py` pool panels, alert texts, docs: host-and-vm, disaster-recovery, services README); the ZFS alert already covers any pool by name.
- [ ] **Reseat the 256 GB M.2 SSD in the Proxmox host** (connection errors; flash healthy), then recheck its SMART counters. → [host-and-vm.md](../architecture/host-and-vm.md#proxmox-host)
- [ ] **Off-site copy** of the photos, database dumps and secrets (e.g. Backblaze B2).

## 🌐 Mush (public since 2026-10-11)

- [ ] Test a real sign-up on a phone off the tailnet (Turnstile in a real browser). Optional: Google sign-in (disabled on the server).
- [ ] **Delete the old Vercel project** (`pokemush.vercel.app`) once Google lists the own domain instead, around December 2026. Until then it only redirects (308) to the own domain.

## 🎮 Game streaming (live since 2026-11-23)

Wolf streams Steam games from the RTX to the Retroid Pocket Flip 2 (Moonlight). → [services/game-streaming.md](../services/game-streaming.md)

- [ ] Test streaming away from home (Tailscale on the Retroid).
- [ ] Retest the Shadow of the Colossus PS4 port when a faster release comes out (v0.76.2: 16–26 FPS, CPU-bound).
- [ ] Optional: FileBrowser for browser uploads, if Samba isn't enough.
- [ ] **Ghost of Tsushima: black screen on the stream** (shelved 2026-12-02). The game renders (~28 fps in its log) but its frames never reach Wolf's compositor; the 610 driver didn't fix it. Retry after a Wolf, GE-Proton or vkd3d-proton update. Untried: `gamescope -f -- %command%` as launch options, a monitor on the 2060 outside Wolf, Sunshine for this one game.

## 👪 Family access (started 2026-12-09)

Family use a few apps from one simple page, over Tailscale, and can't reach anything else. `monitor.<domain>` stays the admin dashboard.

1. [ ] **Passwords first:** set Jellyfin's admin password; turn on Forms login (always required) in Sonarr, Radarr and Prowlarr. Anything on the LAN must ask for a password, because visitors use the main Wi-Fi. → [services/media.md](../services/media.md)
2. [ ] **HTTPS names** for Jellyfin and Kavita (later the family page), so everything family uses goes through nginx on 443. `media.` and `books.` done (2026-12-10); `requests.` (Seerr) is served since 2026-12-20, DNS record still to add; the family page gets its name when it exists.
3. [ ] **Family page:** the dock design, responsive (phone = tile grid; TVs use the Jellyfin app). Main apps big at the top, the rest under "More". Live numbers come from a cron script that writes `status.json`, so no API keys reach the browser. Then remove the unused Homepage container.
4. [ ] **Accounts:** one non-admin account per person in Jellyfin, Immich and Kavita.
5. [ ] **Tailscale access rule:** `group:family` reaches only the VM on port 443; test with one person, then invite the rest.
6. [ ] **Seerr** (Jellyseerr's new name) for requests, signing in with Jellyfin accounts. Running since 2026-12-20; still needs its DNS record and first-time setup. Downloads wait for Mullvad (below).
7. [ ] **Getting-started note** for family: install Tailscale, sign in, bookmark the page.

## 🟡 Mid-term infrastructure upgrades

- [ ] **Tune Immich jobs:** lower job concurrency in Admin → Jobs and run face detection / smart search overnight. → [services/immich.md](../services/immich.md#memory-and-cpu)
- [ ] **Small memory settings:** `OLLAMA_MAX_LOADED_MODELS=1` for Ollama; `NODE_OPTIONS=--max-old-space-size=768` for n8n (cleans up before its 1 GiB cap). → [ai-tools](../services/ai-tools.md)
- [ ] **Pi-hole as the tailnet's DNS** for ad blocking.
- [ ] **Try Magnitude on the desktop** ([magnitudedev/magnitude](https://github.com/magnitudedev/magnitude)): runs MoE models bigger than VRAM by spreading them over VRAM, RAM and SSD. Test Qwen4 35B-A3B on the RX 9070 XT (AMD runs on Vulkan; RDNA4 support unconfirmed). Not for the server: its 2060 holds Ollama and the bulk disk is HDD. Keep the model files on `/mnt/tank/models/` and copy the one to run onto the desktop's SSD.
- [ ] **Renew Mullvad** (gluetun down since ~2026-09-27). Afterwards:
  - `docker restart gluetun qbittorrent`;
  - remove both from `/etc/homelab-alerts/silence` and un-pause Kuma's qBittorrent monitor;
  - note the paid-until date for a renewal reminder.

  → [services/media.md](../services/media.md)
- [ ] **Homelab monitor (prototype live 2026-10-25):** fix the Grafana dashboards; the owner looked at them and they're not what they want yet (changes to be listed later; edit `make-dashboards.py`, not the JSON). Then add `grafana.db` to the nightly dumps. Later: cAdvisor for per-container stats, a SMART exporter on the host. → [services/management.md](../services/management.md#homelab-monitor-httpsmonitorexamplecom)
- [ ] **Upgrade Supabase** (Mush's backend, internet-facing): every image is pinned, Kong from mid-2025. Follow upstream's self-hosting compose and upgrade the set together. Also later: Immich within v3 (read notes), Uptime-Kuma v2.

## ⚪ Backlog / wishlist

- [ ] Web terminals (ttyd sidecars) and embedded game terminals.
- [ ] Custom React dashboard with live service integration (Mush + Supabase).

## ✅ Done

- ✅ Wildcard certificate re-issued after the 2026-12-03 cleanup deleted it; certificate checks added to `homelab-alerts`, apt pinned against `certbot`, cleanup rules written (2026-12-10). → [incident log](../runbooks/incident-log.md)

- ✅ Patching set up: first full round (apt incl. kernel, all `:latest` stacks except Wolf/Immich/Supabase), daily Debian security updates, Diun new-image posts and a monthly reminder in `#homelab`; NVIDIA held at 615 (2026-12-03). → [maintenance](../runbooks/maintenance.md#update-containers)
- ✅ Terraria on 1.4.6.2 via a local image (2026-12-03). → [gaming](../services/gaming.md)
- ✅ Cleanup: build cache, npm/apt caches, unused images, kernels 6.1.0-51/52, old config and cert backups, old Ghost prefix removed; disk 135 → 102 GB (2026-12-03).
- ✅ NVIDIA driver back to 615.71.09 after the 610 test; Wolf driver volume rebuilt, NVENC confirmed (2026-12-03). → [game-streaming](../services/game-streaming.md)
- ✅ VNC port 5900 closed: screen 2's x11vnc had an unwanted IPv6 listener with no password (2026-11-23). → [incident log](../runbooks/incident-log.md)
- ✅ Game streaming: Wolf + Moonlight on the Retroid, 300 GiB games disk with Backup off, automatic game mode that frees the GPU, Slay the Spire 2 at 1080p60 (2026-11-23). → [game-streaming](../services/game-streaming.md)
- ✅ Samba shares `games` and `transfer` (LAN + tailnet, login required) (2026-11-23). → [services](../services/README.md#file-sharing-samba)
- ✅ Desktop power control: `desktop-llm` wakes the desktop from sleep (Wake-on-LAN), starts LM Studio and loads Qwen; `desktop-llm sleep` puts it back to sleep.
- ✅ Monitoring alerts to Discord `#homelab`: a server-health script, plus Uptime-Kuma restored with 22 monitors; Kuma and Jellyfin added to the nightly dumps (2026-10-13).
- ✅ Media apps' pre-Sep-8 settings restored and fixed for the current setup; logins off except Kavita (2026-10-12).
- ✅ VM memory watch closed: 22 GB VM; swap 1.5 of 8 GB after a day of use, down from 5.7 GB before the RAM upgrade (2026-10-12).
- ✅ Mush's main address is its own domain: canonical, sitemap and share tags moved; the old Vercel copy redirects every path there (2026-10-12).
- ✅ Mush rebuilds itself from GitHub every 5 minutes (`mush-update.sh`: tests, build, then swap), with cache rules in its nginx (2026-10-12).
- ✅ Mush binder backgrounds fixed: storage policy for `binder-backgrounds` added by the owner (2026-10-12).
- ✅ Mush and its Supabase API public through the Cloudflare Tunnel; Studio not exposed; sign-ups need Cloudflare Turnstile (2026-10-11).
- ✅ VM on kernel 6.1.0-53, Ollama still 100 % on the GPU (2026-10-11).
- ✅ VM 100 resized to 22 GB / 8 vCPU after the host RAM upgrade (2026-10-11).
- ✅ Nightly VM backups confirmed succeeding (2026-10-04).
- ✅ n8n's Google OAuth app published to production (2026-10-04).
- ✅ Unknown device removed from the tailnet (2026-10-04).
- ✅ Cloudflare: one API token left (DNS-only); dead token removed from `~/docker/.env` (2026-10-04).
- ✅ Duplicate apt certbot removed; only the snap certbot runs (2026-10-04).
- ✅ All 51 OS updates installed (2026-10-04).
- ✅ 2FA: Tailscale and Cloudflare log in with Google, which has 2-Step Verification (2026-10-04).
- ✅ Duplicate Playit agent removed; only the container runs (2026-10-04).
- ✅ Stirling-PDF heap dumps turned off (2026-10-04).
- ✅ Docker log rotation (10 MB × 3) (2026-10-04).
- ✅ Immich photos copied nightly to a fastpool disk (2026-10-04). → [maintenance](../runbooks/maintenance.md#nightly-immich-photo-copy)
- ✅ Nightly database dumps of Vaultwarden, n8n, Immich and Supabase (2026-10-04). → [maintenance](../runbooks/maintenance.md#nightly-app-database-dumps)
- ✅ Ollama prompt cache capped at 1 GiB, container at 3 GiB (2026-10-03).
- ✅ Reserved memory for `tailscaled` and `sshd`; smarter Tailscale watchdog (2026-10-03).
- ✅ Monitor and family pages deploy from the private `homelab-pages` repo every 5 minutes (`pages-update.sh`, 2026-12-10).
- ✅ Portfolio rebuilds itself from GitHub every 5 minutes (`portfolio-update.sh`, 2026-09-29).
- ✅ Data disk no longer reserves its full 1.5 TB on hddpool (`refreservation=none`, checked 2026-09-28).
- ✅ First Proxmox backup of VM 100: storage `hddpool-backups` (600 GiB), 46 GB archive in 2 h 51 min, VM never paused. Nightly job at 05:00, keep-last 7 (2026-09-27/28).
- ✅ Daily `fstrim` at 04:30 instead of weekly, so the backup doesn't read deleted blocks (2026-09-27).
- ✅ VM RAM 12 → 11 GB so the host keeps enough RAM during backups (2026-09-27).
- ✅ Ollama runs on the GPU: NVIDIA driver 615, container toolkit reinstalled, `qwen3:8b` at ~63 tokens/s, model kept loaded (2026-09-26).
- ✅ VM CPU type `host` and QEMU guest agent on, in Proxmox and in the VM (2026-09-26).
- ✅ Minecraft: original world restored after the 2026-09-24 move had left it behind; `mc-backup` now backs up the live folder (2026-09-26). → [incident log](../runbooks/incident-log.md)
- ✅ n8n Gmail credential reconnected (2026-09-26).
- ✅ Immich memory capped (server 4 GiB, ML 2 GiB).
- ✅ Media and backups on the HDD pool: 1.5 TB `hddpool` virtual disk at `/mnt/tank` (2026-09-24).
- ✅ Checked the host's ZFS RAM cache: capped at 1.5 GB, not competing with the VM (2026-09-26).
- ✅ Terraria backup cron points at `/srv/games/terraria` again.
- ✅ Vaultwarden reachable at its HTTPS name, **real vault restored** (it had silently been running on an empty database since 2026-09-08), sign-ups turned off (2026-09-25).
- ✅ VNC / noVNC restricted to Tailscale only (2026-09-25).
- ✅ Audit script + docs workflow (`scripts/audit-homelab.sh`, 2026-09-25).
- ✅ Only the portfolio (via Cloudflare Tunnel) and the game ports are public; the app sites are tailnet-only (verified 2026-09-25).
- ✅ Root disk grown 102 → 502 GB, plus a 1.5 TB data disk (was 88 % full).
- ✅ `pdf.example.com` has HTTPS.
- ✅ Immich deployed.
- ✅ Certificate renewal fully automatic, including the nginx reload (2026-10-04).
- ✅ Monitoring stack running (Prometheus, Grafana, Uptime-Kuma).
- ✅ Stirling-PDF, Gluetun VPN kill switch, Minecraft (tuned Paper) and Terraria servers, Playit tunnels.
- ✅ Remote development over SSH (VS Code Remote-SSH).
