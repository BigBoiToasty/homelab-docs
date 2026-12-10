# Photos and backups

**What exists:** Immich stack (server :2283, postgres, redis, ML), originals on `/mnt/tank/immich`. Nightly: Immich photo copy to `/mnt/photo-copy` (04:10, log `/var/log/immich-photo-copy.log`), Terraria tar (04:00, `/mnt/tank/backups/terraria`, keeps 7), app database dumps (04:40, `/root/backups/app-dumps`), Proxmox backup of VM 100 (05:00, on the host).

**How you reach it:** `https://immich.<domain>` and the Immich phone app over Tailscale.

**Prove it works:**
- `verify-homelab.sh photos backups`.
- Proxmox backup: **can't be checked from the VM** (no SSH to the host). Owner: Proxmox UI → Datacenter → Backup / the node's task log shows last night's job OK.
- A backup only counts once it has been **restored** somewhere. The VM restore test is still open on the roadmap.

**What usually lies:**
- **A fresh file isn't a good backup.** A dump can be written and be empty or truncated. When it matters, open it (`zcat … | head`, `sqlite3 … 'pragma integrity_check'`).
- The photo copy log says `OK` per run. A run that never starts leaves yesterday's `OK`, which is why the check also wants it < 26 h old.
