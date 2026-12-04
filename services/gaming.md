# Gaming stack (`gaming`)

> Compose project `~/docker/gaming` · network `server-net` (+ `host` for Playit).
> **In one line:** Minecraft (Paper) and Terraria servers, reachable from the internet through Playit.gg tunnels, with automatic Minecraft backups.

## Containers

| Container | Image | Ports | Memory cap | Data lives in | Notes |
|---|---|---|---|---|---|
| minecraft | `itzg/minecraft-server:latest` | 25565 (game), 25575 (RCON, `127.0.0.1` only since 2026-11-03) | 5 GiB | `/srv/games/minecraft/data → /data` | `TYPE=PAPER`, `USE_AIKAR_FLAGS`, `INIT_MEMORY=1G`, `MAX_MEMORY=4G`, `ENABLE_RCON`; healthy. Everything (server files **and** `world/`) is inside `data/`; nothing else lives in `/srv/games/minecraft`. |
| mc-backup | `itzg/mc-backup:latest` | — | 512 MiB | reads `/srv/games/minecraft/data` (ro), writes `/mnt/tank/backups/minecraft` | Every 24 h, prunes archives older than 7 days. Reads the same folder as the server (fixed 2026-09-26). |
| terraria | `terraria-local:1.4.6.2`, built from `~/docker/gaming/terraria.Dockerfile` | 7777 tcp+udp | 2 GiB | `/srv/games/terraria/Worlds`, `/srv/games/terraria/configs` | `brammys/terraria` stopped at 1.4.5.7, so the Dockerfile keeps its entrypoint and swaps in the official server files. New version: bump `TV=` (e.g. `1463`) and `docker compose build terraria && docker compose up -d terraria`. Running again since 2026-12-03; watch the restart loop ([incident log](../runbooks/incident-log.md)). Backed up nightly by cron. |
| playit | `ghcr.io/playit-cloud/playit-agent:latest` | host network | none | — | `SECRET_KEY` written literally in compose. The only Playit agent since 2026-10-04; the duplicate host service is disabled ([why](../architecture/networking-and-security.md#24-game-traffic-via-playitgg)). |

## Who can reach it

- **Internet:** Minecraft and Terraria, through Playit. Nothing else in this stack should be tunnelled; check the Playit dashboard that RCON (25575) is not.
- **LAN / tailnet:** the game ports 25565 and 7777. RCON (25575) listens on the VM only.

Access control today:

| Server | Who can join | Recommended |
|---|---|---|
| Minecraft | Anyone with a real Minecraft account (`online-mode=true`), **no whitelist**, no ops | `ENABLE_WHITELIST=true`, `ENFORCE_WHITELIST=true`, `WHITELIST=<names>` in compose, recreate |
| Terraria | **Anyone**, no server password | Add `password=<YOUR_SECRET>` to `serverconfig.txt` |

## Backups

| What | How | Where | State |
|---|---|---|---|
| Minecraft world | mc-backup: RCON `save-off` → `save-all` → tar → `save-on`, so backups are consistent without stopping the server | `/mnt/tank/backups/minecraft` | Working. Verified 2026-09-26: newest archive has `world/level.dat` and all 59 region files |
| Terraria world | Root cron `0 4 * * *` tar of `/srv/games/terraria` | `/mnt/tank/backups/terraria` | Working (archives on 2026-09-25 and 09-26) |

Both backup folders are inside the same VM, so they don't protect against losing the VM. See [the roadmap](../roadmap/ROADMAP.md).

Restoring: [runbooks/disaster-recovery.md §3](../runbooks/disaster-recovery.md#3-per-service-data-recovery).

The 2026-09-24 world mix-up and how to move a server folder safely: [incident log](../runbooks/incident-log.md).

## Why Minecraft is tuned this way (5 GiB cap, `-Xms1G -Xmx4G`)

The JVM flags are Aikar's, added by the image when `USE_AIKAR_FLAGS=true` (see `docker inspect minecraft` for the full list).

- **`-Xmx4G` under a 5 GiB cap:** Java uses memory beyond the heap (metaspace, code cache, GC tables, thread stacks, network buffers), typically 15–25 % extra. The 1 GiB of headroom stops the container limit from killing the server in the middle of a save.
- **`-Xms1G`, not 4G:** `AlwaysPreTouch` claims the starting heap immediately. Starting at 1 GiB avoids pinning 4 GiB while the server is idle.
- **G1 tuning:** targets 200 ms pauses with a large young generation, because most game objects (chunks, entities) die young.
- **Observed:** ~920 MiB at idle.
- **Terraria's 2 GiB cap** is generous (it uses ~50 MiB); it mainly guards against leaks.
