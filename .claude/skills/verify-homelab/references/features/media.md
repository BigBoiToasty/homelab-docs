# Media

**What exists:** media stack: Jellyfin (:8096), Sonarr (:8989), Radarr (:7878), Prowlarr (:9696), Kavita (:5000), LazyLibrarian (:5299), Seerr (:5055, docker0 only), qBittorrent inside `gluetun` (Mullvad VPN, WebUI :8080). Config in `/docker/media/config/<app>`, **except qBittorrent: `/home/<user>/docker/media/config/qbittorrent`** (the one under `/docker/media/config` is an unused old copy). Media on `/mnt/tank/media`.

**How you reach it:** LAN or Tailscale by port; `media.`, `books.` and `requests.` through nginx (Seerr only that way).

**Prove it works:**
- `verify-homelab.sh media containers`.
- Download path (only while Mullvad is paid): gluetun healthy, then search and grab one item in Sonarr, see it land in `/mnt/tank/media`.

**What usually lies:**
- **gluetun "Up" doesn't mean the VPN works.** Health = unhealthy when Mullvad lapsed; that's silenced on purpose until it's renewed.
- **qBittorrent's config lives somewhere odd.** Editing the copy under `/docker/media/config` changes nothing.
- An app answering 200 on `/` can still have its login off. Check Settings → General → Authentication when that's what changed.
