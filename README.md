# Homelab

**Last updated:** 2026-11-23

**What changed:**
- New: [game streaming](services/game-streaming.md) (Wolf + Moonlight) from the RTX, with its own games disk and automatic game mode.
- New: Samba file shares `games` and `transfer` ([services](services/README.md#file-sharing-samba)).
- Host NIC offloads turned off after a network freeze ([incident log](runbooks/incident-log.md)).

## Where to find what

| Folder | What's in it | Start here |
|---|---|---|
| [`architecture/`](architecture/README.md) | Hardware, the VM, disks, network maps, reverse-proxy flow, who can reach what, security | [host-and-vm.md](architecture/host-and-vm.md), [networking-and-security.md](architecture/networking-and-security.md) |
| [`services/`](services/README.md) | One page per app stack: what it does, ports, where its data lives, backups | [services/README.md](services/README.md) (overview table) |
| [`runbooks/`](runbooks/README.md) | Step-by-step guides: routine maintenance, disaster recovery, and the incident log (everything that went wrong and how it was fixed) | [maintenance.md](runbooks/maintenance.md), [incident-log.md](runbooks/incident-log.md) |
| [`scripts/`](scripts/README.md) | `audit-homelab.sh` (snapshot for the docs), `add-site.sh` (add a website) | [scripts/README.md](scripts/README.md) |
| [`roadmap/`](roadmap/ROADMAP.md) | To-do list by urgency, wishlist, and the Done list | [ROADMAP.md](roadmap/ROADMAP.md) |

## What's running

| Area | Apps | Details |
|---|---|---|
| Photos | Immich | [services/immich.md](services/immich.md) |
| Media & books | Jellyfin, Sonarr, Radarr, Prowlarr, qBittorrent (through a VPN), Kavita, LazyLibrarian | [services/media.md](services/media.md) |
| Games | Minecraft (Paper), Terraria, Playit tunnels | [services/gaming.md](services/gaming.md) |
| Game streaming | Wolf (Steam and other apps) to Moonlight; Samba shares | [services/game-streaming.md](services/game-streaming.md) |
| AI & automation | n8n, Ollama (LLM), Stirling-PDF | [services/ai-tools.md](services/ai-tools.md) |
| App backend | Supabase (Postgres, auth, API, storage) | [services/supabase.md](services/supabase.md) |
| Management | Vaultwarden, Homepage, Uptime-Kuma, Dozzle, Prometheus, Grafana | [services/management.md](services/management.md) |
| Websites | Portfolio (public), Mush front-end | [services/web-apps.md](services/web-apps.md) |

## How it fits together

```mermaid
flowchart TB
    subgraph NET["Who connects"]
        PUB["Anyone on the internet"]
        ME["Your devices<br/>(Tailscale on)"]
        LAN["Home network"]
    end

    subgraph EDGE["Ways in"]
        CF["Cloudflare Tunnel"]
        PLAY["Playit.gg"]
        TS["Tailscale"]
    end

    subgraph PVE["Proxmox server · ZFS fastpool (SSD) + hddpool (HDD) · RTX 2060 SUPER"]
        subgraph VM["VM 100 debian-docker · Debian 12 · 8 vCPU · 22 GB RAM"]
            NGINX["nginx-proxy<br/>immich · n8n · pdf · supabase · mush · monitor<br/>.example.com"]
            PORT["portfolio · Mush · Supabase API"]
            GAMES["Minecraft · Terraria"]
            APPS["all apps by port<br/>(Jellyfin, Grafana, Wolf, …)"]
        end
    end

    PUB --> CF --> PORT
    PUB --> PLAY --> GAMES
    ME --> TS --> NGINX
    TS --> APPS
    LAN -. "by IP:port" .-> APPS
```

- **Public (internet):** the portfolio, Mush and its Supabase API (Cloudflare Tunnel), and the two game servers (Playit).
- **Private (Tailscale):** every app. The `*.example.com` names resolve to the server's Tailscale IP, so they only work with Tailscale on.
- **Home network:** can reach apps by `IP:port` without Tailscale.

Details: [architecture/networking-and-security.md](architecture/networking-and-security.md).

## Health snapshot (2026-11-23)

| | Status | Notes |
|---|---|---|
| Containers | 🟡 43/44 running | qBittorrent stopped on purpose until Mullvad is renewed; Terraria restarts itself 30–70 times a day ([incident log](runbooks/incident-log.md)) |
| Disk | 🟢 boot 26 %, data 4 %, games 13 % | 502 GB boot, 1.5 TB data, 150 GB photo copy, 300 GiB games |
| Memory | 🟡 ~6 GB available, swap 5 / 8 GB | 22 GB VM; swap creeps up with Chrome and long Claude sessions |
| Backups | 🟡 on-site only | Nightly VM backup (05:00), app database dumps (04:40), photo copy on fastpool (04:10), game worlds; **nothing off-site**; no test restore yet |
| Drives | 🟠 `sdj` due for replacement | Pending sectors rose again; hddpool is raidz1 ([incident log](runbooks/incident-log.md)) |
| Public exposure | 🔴 one open hole | VNC 5900 answers on the public IPv6 address ([finding 9](architecture/networking-and-security.md#62-findings-and-recommended-fixes)). Otherwise: portfolio, Mush + its API (Cloudflare Tunnel), game servers (no whitelist/password) |
| GPU | 🟢 in use | ~6 of 8 GB VRAM: Ollama, Jellyfin, Whisper when used; game mode frees it while streaming; driver 615 |
| Updates | 🟢 kernel 6.1.0-53 running | No automatic updates |

## 📌 Current Focus & Roadmap

- 🟠 **Urgent:** Replace HDD `sdj`; reseat the host's M.2 SSD; off-site copy of photos and dumps.
- 🌐 **Mush is public** since 2026-10-11; a real phone sign-up test is left.
- 🎮 **Game streaming is live:** next, test it away from home over Tailscale.
- 📊 **Monitor page:** rework the Grafana dashboards.
- 🟡 **Also:** renew Mullvad (VPN alerts are silenced until then), test-restore the VM backup, tune Immich jobs, Pi-hole ad blocking.
- 📋 **Full List:** See [roadmap/ROADMAP.md](roadmap/ROADMAP.md) for detailed task tracking and future architecture plans.

## Keeping these docs current

Pages describe the setup as of the **Last updated** date above. Run the audit script, save the report **outside** the repo, and update the docs from it. Reports are never committed. How-to: [scripts/README.md](scripts/README.md) and [runbooks/maintenance.md](runbooks/maintenance.md#refresh-these-docs).
