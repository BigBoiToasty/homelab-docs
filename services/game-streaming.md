# Game streaming (Wolf)

> Service `wolf` in the `gaming` Compose project (`~/docker/gaming`) · host network · set up 2026-11-23.
> **In one line:** Wolf (Games on Whales) streams games running on the server's RTX 2060 SUPER to Moonlight clients (the Retroid Pocket Flip 2), at home and over Tailscale. Game mode frees the GPU automatically while a game runs.

## How it fits together

```
Moonlight (Retroid, laptop)  ◄── video/audio ──  Wolf (host network, NVENC on the RTX)
                             ── buttons ──────►   └─ app containers it starts: Wolf UI, Steam, RetroArch, ...
```

- **Wolf** is the streaming server. Each Moonlight client gets its own virtual screen; nothing needs a real monitor.
- **Apps** (Steam, Lutris, RetroArch, ES-DE, ...) are containers Wolf starts on demand from `ghcr.io/games-on-whales/*`. Steam keeps running as a "lobby" until it's stopped from Wolf UI or the session is quit.
- **Moonlight** on the client only shows video and sends input. Use plain Moonlight, not the Artemis fork ([wolf#273](https://github.com/games-on-whales/wolf/issues/273)).

## Settings that differ from Wolf's quickstart

| Setting | Value | Why |
|---|---|---|
| `WOLF_RENDER_NODE` | `/dev/dri/renderD129` | The VM has two GPUs; `renderD128` is the virtio display, `renderD129` the RTX |
| `WOLF_USE_ZERO_COPY` | `FALSE` | Zero-copy crashes on the second app launch on NVIDIA ([wolf#501](https://github.com/games-on-whales/wolf/issues/501)) |
| `HOST_APPS_STATE_FOLDER` | `/srv/steam/wolf` | App homes (Steam library, saves) and Wolf's own `cfg/` (config, pairing keys) live on the games disk, not in the VM backup. Losing it only means re-downloading games and re-pairing clients |
| NVIDIA driver | named volume `nvidia-driver-vol`, built from GoW's `nvidia-driver` Dockerfile for driver 615.71.09 | Manual method; the container-toolkit method has an open EGL bug. **Rebuild after every NVIDIA driver update** (below) |
| udev rules | `/etc/udev/rules.d/85-wolf.rules` (from the Wolf repo) | Virtual gamepads via `/dev/uinput` and `/dev/uhid` |

Rebuilding the driver volume after a driver update. The local Dockerfile change points apt at `mirrors.edge.kernel.org`, because `archive.ubuntu.com` was too slow from this network to finish:

```bash
cd ~/docker/gaming && docker build -t gow/nvidia-driver:latest -f nvidia-driver.Dockerfile --build-arg NV_VERSION=$(cat /sys/module/nvidia/version) .
docker compose -f ~/docker/gaming/docker-compose.yml stop wolf && docker volume rm nvidia-driver-vol
docker rm $(docker create --mount source=nvidia-driver-vol,destination=/usr/nvidia gow/nvidia-driver:latest sh)
docker compose -f ~/docker/gaming/docker-compose.yml up -d wolf
```

## Game mode (automatic)

| Piece | What it does |
|---|---|
| `/usr/local/bin/game-mode on\|off\|status` | Stops/starts `ollama n8n stirling-pdf immich_machine_learning` and a private transcription app. Frees ~6 GB VRAM and ~3 GB RAM |
| `/usr/local/bin/game-mode-auto` + `game-mode-auto.service` | Watches Docker events. Game mode **on** when a Wolf app (not Wolf or Wolf UI) starts, **off** when the last one stops |

- Pausing a stream doesn't end game mode; quitting the session (or stopping Steam in Wolf UI) does.
- While on: n8n automations, private transcription, Stirling-PDF and Immich face/smart search are paused. n8n catches up when it starts.
- Quirk: a manual `game-mode on` is undone when a Wolf app later quits.

## Games disk

`/srv/steam` is its own 300 GiB virtual disk (`scsi3`, fastpool) with *Backup* unchecked ([host-and-vm](../architecture/host-and-vm.md)).

| Path | What |
|---|---|
| `/srv/steam/wolf/cfg/` | Wolf config (`config.toml`), certificates, paired clients |
| `/srv/steam/wolf/profile-data/user/WolfSteam/` | Steam's home (`/home/retro` inside the container), library in `.local/share/Steam/steamapps` |
| `/srv/steam/games` → `.../WolfSteam/Games` | Non-Steam games. Steam sees it as `/home/retro/Games`; also the Samba share `games` ([file sharing](README.md#file-sharing-samba)) |

Wolf's container images (wolf, wolf-ui, steam, ~15 GB) are in `/var/lib/docker` on the boot disk.

## Using it

- **Pair a client:** open the server in Moonlight, note the PIN, then open the `Insert pin at http://...:47989/pin/#...` link from `docker logs wolf` and enter it.
- **Restart a stuck stream:** on the Retroid, Start+Select+L1+R1, then long-press the app → *Quit session*. Last resort: `docker restart wolf`.
- **Non-Steam Windows games:** copy the folder to `/srv/steam/games`, then in Steam *Add a Non-Steam Game* → `/home/retro/Games/...exe` → *Properties → Compatibility* → force Proton.
- **Resolution:** match the client screen (Retroid: 1080p60). **Change Moonlight's resolution only when no Steam session is running.** Rejoining a running lobby at a different resolution gives a frozen picture with sound (Wolf log: `invalid buffer size 3686400 < 8294400`). Fix: reconnect at the old resolution, or stop Steam in Wolf UI.

## Known issues seen here

| Symptom | Cause | Fix |
|---|---|---|
| First launch of an app is a black screen | Wolf downloads the app image first; or `Wayland socket was not ready` on the very first try | Wait, quit session, launch again |
| Buttons stop for a few seconds, sticks keep working (StS2) | No disconnect in Wolf or Steam logs; Steam Input suspected (Home button = Guide) | In Steam, game *Properties → Controller → Disable Steam Input* |

## Measured (Slay the Spire 2, 720p, 2026-11-23)

GPU 20 %, NVENC 6 %, 1 GB VRAM, 40 °C, 49 W; Steam + game ~0.5 core and 4 GB RAM; Wolf ~0.3 core.
