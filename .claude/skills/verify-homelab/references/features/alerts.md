# Alerts and monitoring

**What exists:** `homelab-alerts.timer` (every 5 min) → `/usr/local/bin/homelab-alerts.py` → Discord `#homelab` (disks, memory, containers, failed units, backups, Tailscale, certificate). Silence list `/etc/homelab-alerts/silence`. Uptime-Kuma (:3001, 22 monitors). Diun (new images, 09:00). Patch reminder on the 1st.

**How you reach it:** Discord `#homelab`; Kuma's UI; `homelab-alerts.py --dry-run`.

**Prove it works:**
- `verify-homelab.sh alerts` (timer active, last run succeeded, no unsilenced problems).
- After editing the alerts script: fake each new failure in a **copy** of the script with `--dry-run` (it posts nothing), the way the certificate checks were tested.

**What usually lies:**
- **Silence is forever until removed.** gluetun/qbittorrent are silenced until Mullvad is renewed; un-silence then.
- A check that has never fired may be broken. Every check needs one forced-failure test.
- Kuma only knows "answers / doesn't answer". It can't see a deleted certificate, stale backup or a stopped timer; that's what homelab-alerts is for.
