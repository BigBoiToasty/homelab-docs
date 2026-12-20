# Media & books stack (`media`)

> Compose project `~/docker/media` · network `server-net`.
> **In one line:** Jellyfin for watching, Sonarr/Radarr/Prowlarr for finding, qBittorrent (forced through a VPN) for downloading, Kavita and LazyLibrarian for books. The library is currently empty. Jellyfin is at `https://media.example.com` and Kavita at `https://books.example.com` (tailnet-only, since 2026-12-10).

## Containers

| Container | Image | Ports | Memory cap | Data lives in | Notes |
|---|---|---|---|---|---|
| gluetun | `qmcgaw/gluetun:latest` | 8080, 6881 tcp+udp (for qBittorrent) | none | — | Mullvad WireGuard VPN; `NET_ADMIN`, `/dev/net/tun`. **Down since ~2026-09-27: Mullvad subscription lapsed** (qBittorrent offline behind the kill switch until renewed). Private key written literally in compose. |
| qbittorrent | `lscr.io/linuxserver/qbittorrent:latest` | via gluetun | none | `/home/<user>/docker/media/config/qbittorrent → /config`, `/mnt/tank/media/downloads` | `network_mode: service:gluetun`. Config path doesn't follow the `/docker/media/config/*` convention. |
| jellyfin | `jellyfin/jellyfin:latest` | 8096, 8920 | none | `/docker/media/config/jellyfin`, `/docker/media/cache/jellyfin`, `/mnt/tank/media` | Has the GPU (NVENC/NVDEC); healthy. |
| sonarr | `lscr.io/linuxserver/sonarr:latest` | 8989 | none | `/docker/media/config/sonarr`, `/mnt/tank/media` | TV |
| radarr | `lscr.io/linuxserver/radarr:latest` | 7878 | none | `/docker/media/config/radarr`, `/mnt/tank/media` | Movies |
| prowlarr | `lscr.io/linuxserver/prowlarr:latest` | 9696 | none | `/docker/media/config/prowlarr` | Indexer hub for the others |
| kavita | `jvmilazz0/kavita:latest` | 5000 | none | `/docker/media/config/kavita`, `/mnt/tank/media/books` | Book/comic reader; healthy |
| lazylibrarian | `lscr.io/linuxserver/lazylibrarian:latest` | 5299 | none | `/docker/media/config/lazylibrarian`, `/mnt/tank/media/{downloads,books}` | Calibre mod installed |
| seerr | `ghcr.io/seerr-team/seerr:latest` | `172.17.0.1:5055` (nginx only) | 1 GB | `/docker/media/config/seerr` (owned by uid 1000) | Movie and TV requests at `https://requests.example.com` (Jellyseerr's new name). Added 2026-12-20; first-time setup still to do |

**Who can reach it:** LAN and tailnet only (by `http://<server>:<port>`). Jellyfin, Kavita and Seerr also have tailnet-only names through nginx (`media.`, `books.`, `requests.`); Seerr is reachable only that way. None use a tunnel.

## How the VPN kill switch works

1. qBittorrent has **no network of its own**; it lives inside Gluetun's network.
2. Gluetun only lets traffic out through the VPN tunnel. If the VPN drops, torrent traffic stops instead of leaking over your home connection.
3. That's why qBittorrent's ports are published **on the gluetun service**, and why other apps reach it as `gluetun:8080`.
4. After restarting Gluetun, run `docker compose up -d` in `~/docker/media` so qBittorrent reattaches.

Diagram and full detail: [architecture/networking-and-security.md §3](../architecture/networking-and-security.md#3-gluetun-vpn-network-mode-sharing).

## Settings (restored 2026-10-12)

The apps' settings from before the 2026-09-08 path change were copied back from `/root/docker/media/config/<app>` (Sep 7) and adjusted for the current setup: qBittorrent is reached at `gluetun` (it shares gluetun's network), and Sonarr and Radarr translate qBittorrent's `/downloads/` to their `/media/downloads/`. (Backups of the old and replaced settings were deleted 2026-12-03.)

| App | Settings |
|---|---|
| prowlarr | Indexers The Pirate Bay, YTS, Nyaa.si, showRSS; synced to Sonarr and Radarr |
| sonarr | Folders `/media/tv`, `/media/anime`; qBittorrent category `tv-sonarr` |
| radarr | Folder `/media/movies`; qBittorrent category `radarr` |
| jellyfin | Libraries Movies, TV Shows, Anime (`/media/...`); user `root` |
| kavita | Library Books (`/books`) |
| lazylibrarian | Books and downloads folders; qBittorrent label `books` |

**Logins are off** for trusted users on the tailnet (and the home LAN, which can reach the same ports): Sonarr/Radarr/Prowlarr use `AuthenticationMethod` External, Jellyfin's `root` has an empty password, qBittorrent always asks for its login (subnet bypass turned off 2026-12-09; Sonarr/Radarr already store its credentials). Kavita can't turn its login off.

## Backups

None, and they're not critical: app configs are small (`/docker/media/config`, ~35 MB) and the library is empty. Include `/docker/media` in the planned config backup ([roadmap](../roadmap/ROADMAP.md)).
