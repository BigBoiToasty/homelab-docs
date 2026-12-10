# Games

**What exists:** Wolf (game streaming, GPU encoder, Steam library on `/srv/steam`), Minecraft (:25565, RCON on localhost), Terraria (local image `terraria-local`, :7777), Playit tunnel agent, `mc-backup`, `game-mode-idle.timer` (stops an idle lobby after 30 min).

**How you reach it:** Moonlight on the Retroid (Tailscale or LAN); Minecraft/Terraria through Playit for friends.

**Prove it works:**
- `verify-homelab.sh games gpu`.
- Streaming: owner starts a stream on the Retroid; Wolf's log shows `nvcodec`.
- Friends: someone joins through the Playit address.

**What usually lies:**
- **Wolf's images look unused.** It starts them on demand; never remove `gow/*` or `games-on-whales/*`.
- **Terraria restarts quietly** (exit 0, back in seconds, so Kuma never sees it down). Watch `RestartCount`.
- Minecraft "healthy" only means the process answers; a join through Playit is the real test.
