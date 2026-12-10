# Public sites (Cloudflare Tunnel)

**What exists:** `cloudflared` (systemd) → apex → `portfolio-web` (:8090), `mush.` → `mush-frontend` (:8085), Supabase API paths → Kong (:8000). Ingress rules live in the Cloudflare dashboard. Deploys: `portfolio-update.sh` and `mush-update.sh` from cron every 5 min. These don't go through nginx.

**How you reach it:** the public internet, `https://<domain>` and `https://mush.<domain>`.

**Prove it works:**
- `verify-homelab.sh public`.
- After a Mush change: a real sign-up or login on a phone **off Wi-Fi and off Tailscale** (owner).

**What usually lies:**
- Testing from the VM goes out and back through Cloudflare, but a phone on Tailscale may take a different path. Real proof is a phone on mobile data.
- A deploy script can "succeed" and leave the old build running. Check the page actually changed.
