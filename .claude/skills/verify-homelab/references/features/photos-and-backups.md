# Photos and backups

**What exists:** Immich stack (server :2283, postgres, redis, ML), originals on `/mnt/tank/immich`. Nightly: Immich photo copy to `/mnt/photo-copy` (04:10, log `/var/log/immich-photo-copy.log`), Terraria tar (04:00, `/mnt/tank/backups/terraria`, keeps 7), app database dumps (04:40, `/root/backups/app-dumps`), Proxmox backup of VM 100 (05:00, on the host).

**How you reach it:** `https://immich.<domain>` and the Immich phone app over Tailscale.

**Prove it works:**
- `verify-homelab.sh photos backups`.
- Proxmox backup: `ssh pve-ro backups` (read-only key) lists the backups on the host; last night's must be there. `backup-verify-weekly.timer` checks the integrity of a recent one every Sunday (result in `/var/lib/homelab-alerts/backup-verify.json`).
- A backup only counts once it has been **restored** somewhere. The last VM restore test passed on 2026-12-17; repeat it quarterly (`runbooks/disaster-recovery.md` §5.2).

**What usually lies:**
- **A fresh file isn't a good backup.** A dump can be written and be empty or truncated. When it matters, open it (`zcat … | head`, `sqlite3 … 'pragma integrity_check'`).
- The photo copy log says `OK` per run. A run that never starts leaves yesterday's `OK`, which is why the check also wants it < 26 h old.
