# Feature map

| You changed… | Areas (script name) | File |
|---|---|---|
| nginx conf, a new site, the reverse-proxy stack | `nginx certs` | [nginx-and-certs.md](nginx-and-certs.md) |
| certbot, the Cloudflare token, `/etc/letsencrypt` | `certs nginx` (`--deep`) | [nginx-and-certs.md](nginx-and-certs.md) |
| Cloudflare Tunnel, portfolio, Mush | `public` | [public-sites.md](public-sites.md) |
| any compose file, image update, container restart | `containers` + the app's area | the app's file |
| NVIDIA driver, kernel, reboot, `/etc/modprobe.d` | `gpu` (then everything after a reboot) | [gpu-and-reboot.md](gpu-and-reboot.md) |
| Jellyfin, *arr, Kavita, qBittorrent, gluetun | `media` | [media.md](media.md) |
| Immich, the photo copy | `photos backups` | [photos-and-backups.md](photos-and-backups.md) |
| cron, dumps, backup scripts | `backups alerts` | [photos-and-backups.md](photos-and-backups.md) |
| homelab-alerts, Kuma, silence file | `alerts` | [alerts.md](alerts.md) |
| Wolf, Minecraft, Terraria, Playit | `gpu games` | [games.md](games.md) |
| Tailscale, Samba, SSH, ports, bindings | `network` | [network.md](network.md) |
| apt, snap, cleanup, deleting anything | `packages` + every area you deleted from | [packages-and-cleanup.md](packages-and-cleanup.md) |

**Full sweep** (after a reboot, a patch round or a cleanup): `sudo bash scripts/verify-homelab.sh --deep`, then the manual proofs in every file, top to bottom.
