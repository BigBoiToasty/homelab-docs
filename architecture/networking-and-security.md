# Networking & Security Architecture

> VM 100 `debian-docker`. Addresses masked: LAN `192.168.x.x/24`, tailnet `100.x.x.x` / `<tailnet>.ts.net`, public domains `*.example.com`, VPN tunnel address `10.x.x.x/32`.

## 1. Network layers

| Layer | Implementation | Address space | Who can reach it |
|---|---|---|---|
| Physical / LAN | Proxmox bridge → VM NIC `enp6s18` (virtio), DHCP | `192.168.x.x/24` + SLAAC IPv6 | Any LAN device |
| Overlay | `tailscaled` 1.104.5, interface `tailscale0`, MagicDNS on, not an exit node, no `serve`/`funnel` | `100.x.x.x/32`, `fd7a:115c:a1e0::/48` | Devices on the tailnet (4 peers, 3 online on 2026-11-23) |
| Private HTTPS (tailnet) | **`nginx-proxy` container** (`nginx:alpine`, `reverse-proxy` stack) publishing `:80/:443`; certs from host certbot mounted read-only | Public DNS A records for the tailnet sites (§2.1) point at the VM's **Tailscale IP** (no AAAA). No router port-forward: the home IP does not answer on 443 | Tailnet devices (and the LAN by IP) only. From the internet the names resolve to an unroutable 100.x address |
| Public ingress (HTTP) | **`cloudflared`** systemd service, remotely managed tunnel (token file), 4 edge connections | Apex `example.com` → `portfolio-web` :8090; `mush.example.com` → `mush-frontend` :8085; `supabase.example.com` → Kong :8000 for API paths only (since 2026-10-11) | **Internet** |
| Public ingress (games) | Playit.gg agents (outbound UDP tunnel, no port-forward) | Relay-assigned public endpoints | Internet |
| VPN egress | Gluetun → Mullvad WireGuard | Tunnel `10.x.x.x/32` | Only containers sharing Gluetun's netns |
| Container bridges | Docker `bridge` driver, one per Compose project group | see §4 | Containers on the same bridge + host via published ports |

## 2. Ingress and routing flows

### 2.1 Private HTTPS via `nginx-proxy` (tailnet-only by DNS)

```mermaid
flowchart LR
    C["Tailnet client<br/>(DNS → Tailscale IP)"] -->|"443 TLS"| N["nginx-proxy container<br/>reverse-proxy_default"]
    N -->|"immich → :2283"| IMM["immich_server"]
    N -->|"n8n → 172.17.0.1:5678"| N8N["n8n"]
    N -->|"pdf → :8081"| PDF["stirling-pdf"]
    N -->|"studio → :8000"| KONG["supabase-kong (Studio)"]
    N -->|"private app → 172.17.0.1:8790"| PRIV["private app"]
    N -->|"monitor → page + /grafana/ + /dozzle/"| MON["grafana, dozzle"]
    N -->|"vaultwarden → :8222"| VW["vaultwarden"]
```

| vhost file (`~/docker/reverse-proxy/conf.d/`) | Server name | TLS | Upstream | Answers |
|---|---|---|---|---|
| `books.conf` | `books.example.com` | 443, 80→301 | `host.docker.internal:5000` (Kavita) | 200 |
| `immich.conf` | `immich.example.com` | 443, 80→301 | `host.docker.internal:2283` | 200 |
| `mush.conf` | `mush.example.com` | 443, 80→301 | `host.docker.internal:8085` | unused: Mush's DNS points at the tunnel; safe to delete |
| `n8n.conf` | `n8n.example.com` | 443, 80→301 | `172.17.0.1:5678` | 200 |
| `pdf.conf` | `pdf.example.com` | 443, 80→301 | `host.docker.internal:8081` | 200 |
| `requests.conf` | `requests.example.com` | 443, 80→301 | `host.docker.internal:5055` (Seerr) | 200 (DNS record still to add) |
| (private app) | private | 443, 80→301 | `172.17.0.1:8790` (30 MB uploads, 300 s timeout) | 200 |
| `media.conf` | `media.example.com` | 443, 80→301 | `host.docker.internal:8096` (Jellyfin) | 302 to its web app |
| `monitor.conf` | `monitor.example.com` (DNS A record to the VM's tailnet IP) | 443, 80→301 | `/` static page from `www/monitor` (nginx-proxy mounts `./www` read-only); `/grafana/` → `172.17.0.1:3005` with websocket upgrade | 200 |
| `vaultwarden.conf` | `vaultwarden.example.com` | 443, 80→301 | `host.docker.internal:8222` | 200 (DNS record still to add) |
| `supabase.conf` | `studio.example.com` | 443, 80→301 | `host.docker.internal:8000` (Kong; `/` is Studio) | 401 (Studio login prompt; expected) |

How it is wired:

- nginx runs in its own bridge (`reverse-proxy_default`) and reaches every upstream **through the host**. `host.docker.internal` is mapped to the host gateway in the compose file (`extra_hosts: host-gateway`). The `n8n` vhost uses the literal `docker0` address `172.17.0.1`, which works because the host owns that address even while `docker0` has no attached containers. Change it to `host.docker.internal` for consistency.
- Consequence: every upstream must be **published on the host**. Published on `0.0.0.0` it is also reachable directly from the LAN and tailnet on its own port, bypassing nginx (see §5). To keep an nginx-fronted app off the LAN, publish it on `172.17.0.1` (the `docker0` address nginx uses), not `127.0.0.1`, which nginx can't reach: n8n (`172.17.0.1:5678`, since 2026-11-03) and a private app (`172.17.0.1:8790`) do this.
- The Supabase vhost now routes everything to Kong. Studio stays bound to `127.0.0.1:3002` and is no longer publicly routed; reach it over SSH port-forward or Tailscale.
- The host-native nginx package is still installed but `inactive` and `disabled`. Remove it, or leave it disabled so it never races the container for :80/:443.
- `nginx -t` inside the container passes.

**Certificates:** one wildcard certificate (`example.com`, `*.example.com`) serves every site. The snap certbot renews it through Cloudflare DNS, and the renewal config's deploy hook (`docker exec nginx-proxy nginx -s reload`) reloads `nginx-proxy` afterwards. The Cloudflare token is in `/root/.secrets/cloudflare.ini` (`600`). `/etc/letsencrypt` is bind-mounted read-only into `nginx-proxy`; if the folder is ever deleted and recreated, restart the container so the mount sees the new one. Never `apt purge certbot`: Debian's purge script deletes `/etc/letsencrypt` (it did on 2026-12-03), so apt is pinned to never install it.

### 2.2 Cloudflare Tunnel

| Property | Value |
|---|---|
| Service | `cloudflared.service` (systemd, enabled), binary `/usr/local/bin/cloudflared` |
| Version | Installed from Cloudflare's apt repository (2026.12.0 on 2026-12-10); updated in the monthly patch round, not by unattended-upgrades (security only). `cloudflared-update.timer` is disabled and can't work: `cloudflared update` refuses apt installs |
| Mode | Remotely managed: token read from a token file (`--token-file`), not on the command line |
| Ingress rules | Defined in the Cloudflare dashboard (not visible on the VM). Since 2026-10-11: apex → `http://localhost:8090`; `mush` → `http://localhost:8085`; `supabase` with path regex `^/(auth\|rest\|storage\|realtime)/v1/` → `http://localhost:8000`; everything else → 404. Verified from outside 2026-10-11: Mush 200, `supabase/` 404 (Studio hidden), `/rest/v1/` 401 without a key, sign-up without a Turnstile token refused, realtime websocket 101 |
| Health | `/ready` on `127.0.0.1:20241` reports 4 ready connections |

**Public exposure model (verified 2026-10-11):** the internet sees exactly five things:

1. The static portfolio on the apex domain, via the tunnel.
2. The Mush website (`mush.`), via the tunnel.
3. The Supabase API paths (`supabase.` + `/auth|rest|storage|realtime/v1/`), via the tunnel. Studio and Kong's other routes are not reachable.
4. Minecraft via Playit.
5. Terraria via Playit.

Everything else, including the remaining nginx vhosts, resolves to the Tailscale IP and needs tailnet membership, or LAN access by raw IP. The home IP is not in DNS and has no port-forwards. To publish another app later, add a tunnel hostname (optionally behind Cloudflare Access) rather than opening router ports.

### 2.3 Tailscale mesh

```mermaid
flowchart TB
    subgraph TAILNET["<tailnet>.ts.net (MagicDNS)"]
        VM["debian-docker<br/>100.x.x.x"]
        P["4 peers"]
    end
    P <-->|WireGuard, direct or DERP| VM
    VM -->|"any 0.0.0.0-published port<br/>e.g. jellyfin:8096, grafana:3005"| DOCKER["Docker published ports"]
    VM -->|"sshd :22"| SSH["VS Code Remote-SSH"]
    VM -->|"noVNC :3010 / :3011, VNC :5900 / :5901"| VNC["Browser screens 1 and 2"]
```

- The VM advertises no subnet routes and is not an exit node; tailnet peers reach only the VM's own ports. No `serve`/`funnel` configuration.
- MagicDNS gives `debian-docker.<tailnet>.ts.net`; use it instead of the raw `100.x.x.x` address.
- `tailscaled` listens on UDP `41641` and two TCP ports bound to the tailnet addresses only.
- **Watchdog:** root cron every 5 minutes runs `/usr/local/bin/tailscale-watchdog.sh`, which restarts `tailscaled` if `100.100.100.100` doesn't answer, but skips the restart when the VM is out of memory. Log: `/var/log/tailscale-watchdog.log`.
- **Reserved memory:** `tailscaled` and `sshd` have `MemoryMin` and `OOMScoreAdjust=-900` (drop-ins in `/etc/systemd/system/{tailscaled,ssh}.service.d/`).
- Tailscale adds its own nftables chains; the host `INPUT` policy is otherwise `ACCEPT` and `DOCKER-USER` is empty (no ufw, no fail2ban).

### 2.4 Game traffic via Playit.gg

Playit establishes an *outbound* UDP session to the relay, so no router port-forward is needed for `25565/tcp` (Minecraft) or `7777/tcp+udp` (Terraria). One agent carries every tunnel on the account, so both games share it.

Only the `playit` container runs the agent (`gaming` project, `network_mode: host`). The old host `playit.service` is disabled; don't re-enable it, or the two fight over the same secret.

## 3. Gluetun VPN network-mode sharing

```mermaid
flowchart LR
    subgraph NS["Shared network namespace (gluetun)"]
        G["gluetun<br/>cap NET_ADMIN · /dev/net/tun<br/>WireGuard → Mullvad<br/>kill-switch firewall"]
        Q["qbittorrent<br/>network_mode: service:gluetun<br/>WEBUI_PORT=8080"]
    end
    H["Host 0.0.0.0:8080 (WebUI)<br/>0.0.0.0:6881 tcp/udp (peers)"] -->|published on gluetun| G
    G -->|tun0 only| M["Mullvad"]
    Q -. "all sockets exist in gluetun's netns" .- G
    ARR["prowlarr / sonarr / radarr (server-net)"] -->|"http://gluetun:8080"| G
```

How it works and why it is safe:

1. `qbittorrent` has **no network interface of its own**. At runtime its network mode is `container:gluetun`, so every socket it opens is inside the VPN namespace.
2. Gluetun's built-in firewall only allows traffic out through `tun0` and to the WireGuard endpoint. If the tunnel drops, qBittorrent's packets are dropped, not leaked over the host NIC: a kill switch by construction.
3. Ports for qBittorrent must be published **on the gluetun service** (they are: `8080`, `6881/tcp+udp`).
4. `depends_on: gluetun` starts qBittorrent after Gluetun. A Gluetun restart recreates the namespace, so run `docker compose up -d` in `media` afterwards to reattach qBittorrent.
5. Other `server-net` containers address qBittorrent as `gluetun:8080`.

Gluetun also exposes but does not publish `8000` (control server), `8888` (HTTP proxy), `8388` (Shadowsocks) and `1080` (SOCKS). They are reachable only from `server-net`.

Secrets involved: `WIREGUARD_PRIVATE_KEY=<YOUR_SECRET>` and `WIREGUARD_ADDRESSES=10.x.x.x/32`. The private key is **still written literally** in `media/docker-compose.yml` (verified 2026-09-25 without printing it). Move it to the project `.env` and reference `${WIREGUARD_PRIVATE_KEY}`.

## 4. Docker networks

| Network | Driver | Subnet | Members | Purpose |
|---|---|---|---|---|
| `server-net` (external, pre-created) | bridge | `172.22.x.x/16` | 21: all of `ai-tools`, `gaming` (except playit and wolf), `media`, `management` | Single flat service network so Homepage, Prometheus, the *arr apps and n8n resolve each other by container name |
| `supabase_default` | bridge | `172.18.x.x/16` | 11 | Supabase internal mesh; only Kong, Studio and the pooler publish ports |
| `immich_default` | bridge | `172.21.x.x/16` | 4 | Immich server, ML, Postgres, Valkey |
| (private app) | bridge | `172.24.x.x/16` | 2 | private app |
| `mush_default` | bridge | `172.19.x.x/16` | 1 | mush-frontend |
| `portfolio_default` | bridge | `172.20.x.x/16` | 1 | portfolio-web |
| `reverse-proxy_default` | bridge | `172.23.x.x/16` | 1 | nginx-proxy; reaches upstreams via the host gateway |
| `bridge` (docker0) | bridge | `172.17.x.x/16` | 0 (link down) | Unused default; its gateway address is the n8n upstream |
| `host` | host | — | `playit`, `wolf` | Playit needs raw UDP on the host; Wolf needs it for Moonlight's ports and the app containers it starts |

`node_exporter` runs with a read-only bind of `/` at `/host` to read host metrics.

Cross-network communication goes through host-published ports, never shared networks. nginx uses `host.docker.internal`; other containers need the same `extra_hosts: ["host.docker.internal:host-gateway"]` entry, or they must join both networks.

## 5. Port matrix

Observed with `ss -tulpn` and `docker ps` (via `scripts/audit-homelab.sh`) on 2026-11-23. "Bind" is the host address; `0.0.0.0` means reachable from the LAN **and** the tailnet.

### 5.1 Host-native listeners

| Port | Proto | Bind | Process | Purpose | Exposure note |
|---|---|---|---|---|---|
| 22 | tcp | `0.0.0.0` / `[::]` | sshd | Remote dev (VS Code SSH) | Root + password auth enabled |
| 68 | udp | `0.0.0.0` | dhclient | DHCP | Expected |
| 111 | tcp/udp | `0.0.0.0` / `[::]` | rpcbind | NFS client support (no NFS mounts) | Disable until NFS is used |
| 139, 445 | tcp | `0.0.0.0` / `[::]` | smbd (Samba) | File shares `games`, `transfer` ([services](../services/README.md#file-sharing-samba)) | Login required; `hosts allow` = loopback, LAN, tailnet only |
| 3010 | tcp | tailnet IP only | websockify / noVNC | Browser VNC for screen 1 (`:99`) | No auth; tailnet-only. **Only while started** (`vnc-tailscale.sh start`); off on 2026-11-03 |
| 3011 | tcp | tailnet IP only | websockify / noVNC | Browser VNC for screen 2 (`:98`, second Chrome) | No auth; tailnet-only |
| 5353 | udp | `0.0.0.0` / `[::]` | avahi-daemon, wolf | mDNS (Wolf announces itself to Moonlight) | avahi not needed on a server |
| 5900 | tcp | tailnet IP only | x11vnc `-nopw` | Raw VNC to screen 1 (`:99`) | No password; tailnet-only. Only while started |
| 5901 | tcp | tailnet IP only | x11vnc `-nopw` | Raw VNC to screen 2 (`:98`) | No password; tailnet-only |
| 8765 | tcp | `172.22.0.1` (server-net gateway) | python3 (private listener) | n8n pings it after a workflow run | Docker network only; token required |
| 9222 | tcp | `127.0.0.1` | Chrome (screen 2) | Remote debugging | Loopback only |
| 20241 | tcp | `127.0.0.1` | cloudflared | Tunnel metrics / `/ready` | Loopback only |
| 37700 | tcp | `127.0.0.1` | bun (claude-mem worker) | Dev tooling | Loopback only |
| 47984, 47989, 48010 tcp · 47998–48000, 48100, 48200 udp | tcp/udp | `0.0.0.0` (host network) | wolf | Moonlight game streaming ([game-streaming](../services/game-streaming.md)) | LAN + tailnet (not forwarded on the router); streaming needs a PIN-paired client. The 47989 pairing page is plain HTTP |
| 41641 | udp | `0.0.0.0` / `[::]` | tailscaled | WireGuard | Expected |
| 2 × tcp | tcp | tailnet IPs | tailscaled | Tailscale internals | Tailnet only |
| ephemeral | udp | `0.0.0.0` | playitd ×4, cloudflared ×4, avahi ×2, tailscaled ×2 | Outbound client sockets | Expected |

Host nginx no longer listens; :80/:443 belong to the `nginx-proxy` container (below).

### 5.2 Docker-published ports

| Host port | Container port | Bind | Container | Stack | Service |
|---|---|---|---|---|---|
| 80, 443 | 80, 443 | `0.0.0.0` | nginx-proxy | reverse-proxy | Public HTTPS entry |
| 2283 | 2283 | `0.0.0.0` | immich_server | immich | Photos (nginx-fronted) |
| 3000 | 3000 | `0.0.0.0` | homepage | management | Dashboard |
| 3001 | 3001 | `0.0.0.0` | uptime-kuma | management | Status monitor |
| 3002 | 3000 | `127.0.0.1` | supabase-studio | supabase | Studio UI (loopback only) |
| 3005 | 3000 | `0.0.0.0` | grafana | management | Dashboards |
| 5000 | 5000 | `0.0.0.0` | kavita | media | Book/comic reader |
| 5055 | 5055 | `172.17.0.1` | seerr | media | Movie and TV requests (nginx-fronted, docker0 only) |
| 5299 | 5299 | `0.0.0.0` | lazylibrarian | media | Book automation |
| 5432 | 5432 | `127.0.0.1` | supabase-pooler | supabase | Postgres session mode (Supavisor) |
| 5678 | 5678 | `172.17.0.1` | n8n | ai-tools | Automation (nginx-fronted, docker0 only since 2026-11-03) |
| 6543 | 6543 | `127.0.0.1` | supabase-pooler | supabase | Postgres transaction mode |
| 6881 | 6881 | `0.0.0.0` tcp+udp | gluetun (for qbittorrent) | media | BitTorrent peer port |
| 7777 | 7777 | `0.0.0.0` tcp+udp | terraria | gaming | Game server (also via Playit) |
| 7878 | 7878 | `0.0.0.0` | radarr | media | Movies |
| 8000 | 8000 | `0.0.0.0` | supabase-kong | supabase | Supabase API gateway (nginx-fronted) |
| 8080 | 8080 | `0.0.0.0` | gluetun (for qbittorrent) | media | qBittorrent WebUI |
| 8081 | 8080 | `0.0.0.0` | stirling-pdf | ai-tools | PDF tools (nginx-fronted) |
| 8085 | 80 | `0.0.0.0` | mush-frontend | mush | React SPA (nginx-fronted) |
| 8090 | 80 | `0.0.0.0` | portfolio-web | portfolio | Static portfolio site |
| 8096 | 8096 | `0.0.0.0` | jellyfin | media | Media server HTTP |
| 8222 | 80 | `172.17.0.1` | vaultwarden | management | Password manager (nginx-fronted) |
| 8443 | 8443 | `0.0.0.0` | supabase-kong | supabase | Supabase API gateway (TLS) |
| 8790 | 8790 | `172.17.0.1` | private app | private app | Private app (nginx-fronted, docker0 only) |
| 8888 | 8080 | `172.17.0.1` | dozzle | management | Container logs (Docker socket, read-only), via `monitor.example.com/dozzle/` |
| 8920 | 8920 | `0.0.0.0` | jellyfin | media | Media server HTTPS |
| 8989 | 8989 | `0.0.0.0` | sonarr | media | TV |
| 9090 | 9090 | `127.0.0.1` | prometheus | management | Metrics (Grafana reads it inside `server-net`) |
| 9696 | 9696 | `0.0.0.0` | prowlarr | media | Indexers |
| 11434 | 11434 | `172.17.0.1` | ollama | ai-tools | LLM API (unauthenticated; off the LAN) |
| 25565 | 25565 | `0.0.0.0` | minecraft | gaming | Game (also via Playit) |
| 25575 | 25575 | `127.0.0.1` | minecraft | gaming | **RCON** (password-protected admin console) |

Internal-only (exposed, not published): node_exporter `9100`, nvidia-exporter `9835`, supabase-db `5432`, supabase-rest `3000`, supabase-meta `8080`, supabase-storage `5000`, supabase-imgproxy `8080`, immich_postgres `5432`, immich_redis `6379`, gluetun `8000/8388/8888/1080`, kong `8001-8004/8444-8447`.

## 6. Security posture

### 6.1 What is done well

- Every vhost has valid TLS with an 80→301 redirect.
- The tunnel token is read from a file instead of the unit's command line, so it does not appear in `ps` or `systemctl show`.
- Torrent traffic is namespace-isolated behind a WireGuard kill switch.
- Tailscale provides authenticated remote access without opening SSH to the internet; the watchdog self-heals the daemon.
- Supabase Studio is loopback-only and no longer publicly routed.
- Dozzle mounts the Docker socket read-only; no container runs `--privileged` (Wolf gets its devices one by one).
- The docs repo `.gitignore` excludes `.env`, `*.key`, `*.pem`, `secrets/`, `*.log` and audit reports.

### 6.2 Findings and recommended fixes

| # | Severity | Finding | Fix |
|---|---|---|---|
| 1 | Accepted | `sshd` allows root login with a password (no SSH keys) | The Proxmox console is an equal way in, and both are reachable only from the family LAN or Tailscale (Google 2FA) (owner, 2026-10-05). Proxmox 2FA also declined: only the owner and family are on the tailnet (owner, 2026-10-06). Keep the Proxmox and VM root passwords strong and different. |
| 2 | Accepted (partly fixed 2026-11-03) | No host firewall; apps listen on the LAN | Kept on purpose: the LAN is the way back in if Tailscale breaks (SSH, Proxmox UI) and media apps/Grafana are used there. Taken off the LAN on 2026-11-03: Vaultwarden, n8n, Ollama, Dozzle, Prometheus, the Supabase pooler and Minecraft RCON. For more: guest Wi-Fi for visitors, or bind to `172.17.0.1` (nginx-fronted) / `127.0.0.1` (used only on the VM). |
| 3 | ✅ Fixed 2026-11-03 | n8n listened on `0.0.0.0:5678` (reachable from the LAN) | Now `172.17.0.1:5678`: only through nginx (tailnet) and from the VM. |
| 4 | Medium | `homepage` mounts the Docker socket **read-write** (`wolf` too, but it needs it: finding 11) | Add `:ro` for homepage. |
| 5 | Medium | Secrets written literally in compose files: Gluetun `WIREGUARD_PRIVATE_KEY` (`media`), Minecraft/mc-backup `RCON_PASSWORD` and Playit `SECRET_KEY` (`gaming`) | Move to each project's `.env`, reference as `${VAR}`. |
| 6 | Accepted | `.env` files are mode `644` | Only root and the owner log in (owner, 2026-10-04). |
| 7 | ✅ Fixed 2026-12-03 | No `unattended-upgrades` | Security updates install daily (no kernel/NVIDIA, no reboot); full patch round monthly with a Discord reminder ([maintenance](../runbooks/maintenance.md#update-the-os)). |
| 8 | Low | avahi and rpcbind listening with no consumer | `systemctl disable --now avahi-daemon rpcbind`. |
| 9 | ✅ Fixed 2026-11-23 | Screen 2's `x11vnc` also listened on `[::]:5900` with no password (despite `-noipv6`), reachable on the VM's public IPv6 address | `agent-chrome` now starts x11vnc with `-rfbportv6 -1`; nothing listens on 5900 unless screen 1 is started |
| 10 | Medium (unverified) | IPv6 has no NAT: every port published on `[::]` (most apps, Samba, Wolf) is reachable on the VM's public IPv6 address unless the router's IPv6 firewall blocks inbound traffic. The VM's own IPv6 `INPUT` policy is `ACCEPT` | Check the router blocks unsolicited inbound IPv6 (most do by default). If not: an `ip6tables` rule on `enp6s18` allowing only established traffic |
| 11 | Accepted | `wolf` mounts the Docker socket read-write and `/dev`, on the host network (root-equivalent if compromised); its pairing page on 47989 is plain HTTP | Needed to start app containers and virtual gamepads. Reachable only from the LAN and tailnet, and streaming needs a PIN-paired client |

Fixed findings are in the roadmap's [Done list](../roadmap/ROADMAP.md#-done) and the [incident log](../runbooks/incident-log.md).

### 6.3 Token scrubbing rules for this documentation

Apply on every update:

1. **Never copy values** of any variable whose name contains `PASSWORD`, `PASS`, `SECRET`, `TOKEN`, `KEY`, `JWT`, `AUTHKEY`, `PRIVATE`, `ENC`; write `<YOUR_SECRET>`.
2. **Public and overlay addresses:** LAN → `192.168.x.x`, Tailscale → `100.x.x.x` / `<tailnet>.ts.net`, VPN tunnel → `10.x.x.x`, public IPv4/IPv6 never written.
3. **Domains:** real hostnames → `service.example.com`; certificate names → the same placeholder. The domain's first label is also a personal name, so treat it like a domain everywhere, including paths such as `/home/<user>`.
4. **People:** login names and home directories → `<user>`; never write real names.
5. **Docker bridge subnets** may be written with the last two octets masked (`172.22.x.x/16`); container IPs are never listed.
6. **Compose files are summarised, never reproduced.** Only image, ports, limits, mounts and non-secret environment keys are documented.
7. Source material comes from [`scripts/audit-homelab.sh`](../scripts/audit-homelab.sh) (redacted, host-masked by default). Its reports are gitignored and must never be committed. Run the leak check in [scripts/README.md](../scripts/README.md) before every commit.
8. The docs repo `.gitignore` must keep `.env`, `*.key`, `*.pem`, `secrets/`, `*.log` and the audit report patterns.
