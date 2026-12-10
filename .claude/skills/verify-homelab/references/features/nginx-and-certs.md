# nginx and certificates

**What exists:** `nginx-proxy` container (reverse-proxy stack) on :80/:443, one file per site in `~/docker/reverse-proxy/conf.d/`. One wildcard certificate (`<domain>`, `*.<domain>`) from the snap certbot via Cloudflare DNS; token in `/root/.secrets/cloudflare.ini`; renewal config `/etc/letsencrypt/renewal/<domain>.conf` with `renew_hook = docker exec nginx-proxy nginx -s reload`. `/etc/letsencrypt` is bind-mounted read-only into the container.

**How you reach it:** `https://<name>.<domain>` over Tailscale (DNS points at the VM's Tailscale IP).

**Prove it works:**
- `verify-homelab.sh nginx certs` (every `server_name` answers with a certificate that verifies; nginx serves the same certificate as the file on disk).
- After certbot changes: `--deep` (renewal dry-run).
- New site: also open it in a real browser on a phone over Tailscale.

**What usually lies:**
- **nginx serves a deleted certificate from memory.** Sites work until the next restart. Only "served = on disk" catches it.
- **certbot "No renewals were attempted" looks like success.** It means it has nothing to renew: config gone.
- **A recreated `/etc/letsencrypt` is invisible to the container** (the bind mount still points at the deleted folder). Fix: `docker restart nginx-proxy`, after testing the config in a throwaway container.
- **`nginx -s reload` with a broken config keeps the old config running** and only logs an error. Always `nginx -t` first.
- `curl -k` proves nothing about the certificate. The script never uses `-k`.
