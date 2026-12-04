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
docker compose -f ~/docker/gaming/docker-compose.yml rm -sf wolf && docker volume rm nvidia-driver-vol
docker rm $(docker create --mount source=nvidia-driver-vol,destination=/usr/nvidia gow/nvidia-driver:latest sh)
docker compose -f ~/docker/gaming/docker-compose.yml up -d wolf
```

Then check `docker logs wolf | grep 'Using h264'` says `nvcodec`. If Wolf started while the old kernel module was still loaded (reboot pending), GStreamer caches the NVIDIA plugin as broken and Wolf falls back to software `x264`, which survives restarts. Fix after the reboot: `docker exec wolf rm /root/.cache/gstreamer-1.0/registry.x86_64.bin && docker restart wolf`.

## Game mode (automatic)

| Piece | What it does |
|---|---|
| `/usr/local/bin/game-mode on\|off\|status` | Stops/starts `ollama n8n stirling-pdf immich_machine_learning` and a private transcription app. Frees ~6 GB VRAM and ~3 GB RAM |
| `/usr/local/bin/game-mode-auto` + `game-mode-auto.service` | Watches Docker events. Game mode **on** when a Wolf app (not Wolf or Wolf UI) starts, **off** when the last one stops |
| `/usr/local/bin/game-mode-idle` + `game-mode-idle.timer` (5 min) | Stops a Wolf lobby nobody has been **connected** to for 30 min (Discord #homelab warning at ~25 min), which ends game mode. Menus and settings count as connected. State in `/run/game-mode-idle` |

- Disconnecting from a stream doesn't end game mode right away: the lobby keeps running until you quit it in Wolf UI or `game-mode-idle` stops it about 30 min later.
- While on: n8n automations, private transcription, Stirling-PDF and Immich face/smart search are paused. n8n catches up when it starts.
- Quirk: a manual `game-mode on` is undone when a Wolf app later quits.

## Games disk

`/srv/steam` is its own 300 GiB virtual disk (`scsi3`, fastpool) with *Backup* unchecked ([host-and-vm](../architecture/host-and-vm.md)).

| Path | What |
|---|---|
| `/srv/steam/wolf/cfg/` | Wolf config (`config.toml`), `40-steam-mode.sh`, certificates, paired clients |
| `/srv/steam/wolf/profile-data/user/WolfSteam/` | Steam's home (`/home/retro` inside the container), library in `.local/share/Steam/steamapps` |
| `/srv/steam/games` → `.../WolfSteam/Games` | Non-Steam games (Inscryption, SotC, Sekiro, Ghost of Tsushima, BOTW + Cemu). Steam sees it as `/home/retro/Games`; also the Samba share `games` ([file sharing](README.md#file-sharing-samba)) |

Wolf's container images (wolf, steam, nvidia-driver, ~10 GB) are in `/var/lib/docker` on the boot disk.

## Using it

- **Pair a client:** open the server in Moonlight, note the PIN, then open the `Insert pin at http://...:47989/pin/#...` link from `docker logs wolf` and enter it.
- **Two Steam tiles**, same Steam home and library: **Steam** starts in Offline Mode (friends don't see what the server plays); **Steam Online (STS2)** starts online, for Slay the Spire 2 cloud saves. `/srv/steam/wolf/cfg/40-steam-mode.sh` is mounted into both as `/etc/cont-init.d/40-steam-mode.sh` and sets `WantsOfflineMode` in `loginusers.vdf` before Steam starts (online when the app has `STEAM_ONLINE=1`). Quit one session before opening the other.
- **Restart a stuck stream:** on the Retroid, Start+Select+L1+R1, then long-press the app → *Quit session*. Last resort: `docker restart wolf`.
- **Non-Steam Windows games:** copy the folder to `/srv/steam/games`, then in Steam *Add a Non-Steam Game* → `/home/retro/Games/...exe` → *Properties → Compatibility* → force Proton.
- **GOG installers** (`setup_*.exe` + `.bin`): unpack them on the server with `innoextract` (in a throwaway `debian:12-slim` container) into `/srv/steam/games/<Game>`, rather than running the installer under Proton. `innoextract -t` checks the installer's checksums first. Drop installer leftovers (`app/`, `commonappdata/`, `__redist/`).
- **RAR archives:** unpack with RARLAB `unrar` (Debian non-free) in a throwaway `debian:12-slim` container; `unrar t` checks the archive first. The host's `7z` (p7zip 16.02) can list RAR but not unpack it, and Debian's `unar` breaks on files over 2 GB.
- **Wii U games (BOTW):** Cemu 2.6 is the unpacked AppImage in `/srv/steam/games/Cemu` (add `/home/retro/Games/Cemu/AppRun` as a non-Steam game). The base game sits in `Games/BOTW/Game`; update and DLC go in Cemu's `~/.local/share/Cemu/mlc01/usr/title/0005000e/` and `0005000c/` (on the host: `/srv/steam/wolf/profile-data/user/WolfSteam/.local/share/Cemu/mlc01`, not under `Games/`). Steam shortcut **BOTW** boots straight into the game (`-f -g .../code/U-King.rpx`). `~/.config/Cemu/controllerProfiles/controller0.xml` maps Wolf's virtual Xbox One S pad (SDL `030015655e040000ea02000008040000`) to the Wii U GamePad, A/B and X/Y by position; `settings.xml` has Vulkan with async shader compile and no update check. If the buttons do nothing, turn Steam Input off for BOTW: Steam's virtual pad then hides the Xbox pad from Cemu.
- **Scanning Windows downloads:** `clamav/clamav:stable` in a throwaway container (`freshclam` then `clamscan -r`), removed afterwards.
- **Resolution:** match the client screen (Retroid: 1080p60). **Change Moonlight's resolution only when no Steam session is running.** Rejoining a running lobby at a different resolution gives a frozen picture with sound (Wolf log: `invalid buffer size 3686400 < 8294400`). Fix: reconnect at the old resolution, or stop Steam in Wolf UI.

## Known issues seen here

| Symptom | Cause | Fix |
|---|---|---|
| First launch of an app is a black screen | Wolf downloads the app image first; or `Wayland socket was not ready` on the very first try | Wait, quit session, launch again |
| Game ignores the controller after its start screen (Inscryption, GOG) | The PC version has no real controller support (only the console ports do) | Steam Input **on** with the "Keyboard (WASD) and Mouse" template: right stick = joystick mouse, A = left click, B = right click, D-pad = WASD, Start = Escape |
| Buttons stop for a few seconds, sticks keep working (StS2) | No disconnect in Wolf or Steam logs; Steam Input suspected (Home button = Guide) | In Steam, game *Properties → Controller → Disable Steam Input* |

## What runs well here

| Game | Result (2026-11-23) |
|---|---|
| Slay the Spire 2 (native Linux) | Smooth at 1080p60. GPU 20 %, NVENC 6 % |
| Inscryption (GOG, Proton Experimental) | Plays well with a Steam Input mouse layout (above). Its start screen is a play icon that needs a click |
| Shadow of the Colossus (PS4 port AjncSystem/ShadowOfTheColossus-PC v0.76.2, Proton 11.0) | Runs, but **16–26 FPS** with constant hitches: the 4-core i3-12100 is the limit (GPU ~40 %). Installed in `/srv/steam/games/{SotC-PC,CUSA08034}`; retest when the port gets faster |

Expect heavier PC games (Sekiro, Elden Ring) to be CPU-bound too; the VM shares the i3's 8 threads with every other container.

## Measured (Slay the Spire 2, 720p, 2026-11-23)

GPU 20 %, NVENC 6 %, 1 GB VRAM, 40 °C, 49 W; Steam + game ~0.5 core and 4 GB RAM; Wolf ~0.3 core.
