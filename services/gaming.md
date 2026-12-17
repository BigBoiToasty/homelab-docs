# Gaming stack (`gaming`)

> Compose project `~/docker/gaming` · network `server-net` (+ `host` for Playit).
> **In one line:** Minecraft (Paper) and Terraria servers, reachable from the internet through Playit.gg tunnels, with automatic Minecraft backups.

## Containers

| Container | Image | Ports | Memory cap | Data lives in | Notes |
|---|---|---|---|---|---|
| minecraft | `itzg/minecraft-server:latest` | 25565 (game), 25575 (RCON, `127.0.0.1` only since 2026-11-03) | 5 GiB | `/srv/games/minecraft/data → /data` | `TYPE=PAPER`, `USE_AIKAR_FLAGS`, `INIT_MEMORY=1G`, `MAX_MEMORY=4G`, `ENABLE_RCON`; healthy. Everything (server files **and** `world/`) is inside `data/`; nothing else lives in `/srv/games/minecraft`. |
| mc-backup | `itzg/mc-backup:latest` | — | 512 MiB | reads `/srv/games/minecraft/data` (ro), writes `/mnt/tank/backups/minecraft` | Every 24 h, prunes archives older than 7 days. Reads the same folder as the server (fixed 2026-09-26). |
| terraria | `terraria-local:1.4.6.2`, built from `~/docker/gaming/terraria.Dockerfile` | 7777 tcp+udp | 3 GiB | `/srv/games/terraria/Worlds`, `/srv/games/terraria/configs` | `brammys/terraria` stopped at 1.4.5.7, so the Dockerfile keeps its entrypoint and swaps in the official server files. New version: bump `TV=` (e.g. `1463`) and `docker compose build terraria && docker compose up -d terraria`. Running again since 2026-12-03; watch the restart loop ([incident log](../runbooks/incident-log.md)). `stop_grace_period: 60s` so the save on stop isn't cut off (Docker's default is 10 s). Saved every 10 min by cron (below). World `world1expert`: Large, **Expert** (`difficulty=1` in `serverconfig.txt`, which has CRLF line endings), started 2026-12-16. It replaced the Classic `world1`, whose backups were removed at the owner's request. |
| playit | `ghcr.io/playit-cloud/playit-agent:latest` | host network | none | — | `SECRET_KEY` written literally in compose. The only Playit agent since 2026-10-04; the duplicate host service is disabled ([why](../architecture/networking-and-security.md#24-game-traffic-via-playitgg)). |

## Status and join notices

- **`game-status`** (`/usr/local/bin/game-status`, add `--latest` to check terraria.org for a newer build): who's on Terraria and Minecraft, Terraria memory against its cap and its peak, last save, last hourly copy, Playit and the join notifier. Read-only apart from typing `playing` into Terraria's console. Use it instead of checking by hand.
- **Join/leave notices:** `game-join-notify.service` (`/usr/local/bin/game-join-notify.py`) follows both servers' logs and posts "🟢 name joined Terraria" / "⚪ name left" to Discord: `secrets/discord-gaming-webhook` if that file exists, else #homelab. Chat lines can't fake a join. `game-join-notify.py --test '<log line>'` shows what a line would post.
- Players arrive from `172.22.0.1`, the Docker network's gateway, because Playit forwards to the published port.

## Who can reach it

- **Internet:** Minecraft and Terraria, through Playit. Nothing else in this stack should be tunnelled; check the Playit dashboard that RCON (25575) is not.
- **LAN / tailnet:** the game ports 25565 and 7777. RCON (25575) listens on the VM only.

Access control today:

| Server | Who can join | Recommended |
|---|---|---|
| Minecraft | Anyone with a real Minecraft account (`online-mode=true`), **no whitelist**, no ops | `ENABLE_WHITELIST=true`, `ENFORCE_WHITELIST=true`, `WHITELIST=<names>` in compose, recreate |
| Terraria | Anyone with the **server password** (set 2026-12-17: `password=` in `serverconfig.txt`, CRLF line endings; changed live with the console command `password <new>`) | Change it if the address leaks; joins are posted to Discord |

## Backups

| What | How | Where | State |
|---|---|---|---|
| Minecraft world | mc-backup: RCON `save-off` → `save-all` → tar → `save-on`, so backups are consistent without stopping the server | `/mnt/tank/backups/minecraft` | Working. Verified 2026-09-26: newest archive has `world/level.dat` and all 59 region files |
| Terraria world | Root cron `0 4 * * *` tar of `/srv/games/terraria`, keeps 7 days | `/mnt/tank/backups/terraria` | Working. Restore-tested 2026-12-16 |
| Terraria saves | Root cron `5-59/10 * * * *` types `save` into the server console (`/tmp/terraria_input`). Before this, the world was only seen saving when the server stopped (5 days without a save, 2026-12-11 to 12-16) | `world1expert.wld` + `.bak` (the save before) | Since 2026-12-16 |
| Terraria hourly | Root cron `8 * * * *` copies `world1expert.wld` to `world1expert_<hour>.wld`, each overwritten a day later: the last 24 hours, one per hour | `/mnt/tank/backups/terraria/hourly` | Since 2026-12-16. Roll back: stop the server, copy one over `Worlds/world1expert.wld`, start it |

Both backup folders are inside the same VM, so they don't protect against losing the VM. See [the roadmap](../roadmap/ROADMAP.md).

Restoring: [runbooks/disaster-recovery.md §3](../runbooks/disaster-recovery.md#3-per-service-data-recovery).

The 2026-09-24 world mix-up and how to move a server folder safely: [incident log](../runbooks/incident-log.md).

## Why Minecraft is tuned this way (5 GiB cap, `-Xms1G -Xmx4G`)

The JVM flags are Aikar's, added by the image when `USE_AIKAR_FLAGS=true` (see `docker inspect minecraft` for the full list).

- **`-Xmx4G` under a 5 GiB cap:** Java uses memory beyond the heap (metaspace, code cache, GC tables, thread stacks, network buffers), typically 15–25 % extra. The 1 GiB of headroom stops the container limit from killing the server in the middle of a save.
- **`-Xms1G`, not 4G:** `AlwaysPreTouch` claims the starting heap immediately. Starting at 1 GiB avoids pinning 4 GiB while the server is idle.
- **G1 tuning:** targets 200 ms pauses with a large young generation, because most game objects (chunks, entities) die young.
- **Observed:** ~920 MiB at idle.
- **Terraria's 3 GiB cap:** it used 1.3 GiB with one player (2026-12-16); raised from 2 GiB for up to 10 players.
