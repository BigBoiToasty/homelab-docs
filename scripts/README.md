# Scripts

Helper scripts for the homelab. Run them on VM 100 as root.

| Script | What it does | Changes anything? |
|---|---|---|
| [`audit-homelab.sh`](audit-homelab.sh) | Takes a full, redacted snapshot of the VM as Markdown, used to keep these docs accurate | No, read-only |
| [`leak-check.sh`](leak-check.sh) | Git hooks that block commits containing secrets or personal data | No, it only refuses commits |
| [`find-junk.py`](find-junk.py) | Finds leftovers (backup copies, caches, unused folders, images, packages) and rates how sure it is each is junk | No. It only reports; `--plan` writes the commands commented out for you to review |
| [`verify-homelab.sh`](verify-homelab.sh) | Proves the homelab works: one PASS/FAIL line per check (certificates, sites, containers, GPU, media, photos, backups, alerts, games, network, packages). Used by the `verify-homelab` skill in `.claude/skills/` | No, read-only |
| [`models/download-models.sh`](models/download-models.sh) | Downloads the GGUF model archive in [`models/models.tsv`](models/models.tsv) to `/mnt/tank/models`. Each file is pinned to a repo commit and sha256, then checked by [`models/check-gguf.py`](models/check-gguf.py) (well-formed GGUF, no hidden bytes, no code in the chat template). Never runs a model. Self-test: `models/test-check-gguf.py` | Yes: writes to `/mnt/tank/models`; failed files go to `quarantine/` |
| [`reel-digest.py`](reel-digest.py) | Takes the Instagram "Saved items" export (JSON zip) and folder names, and writes `~/reel-digest/digest.md` with each reel's caption plus a transcript (yt-dlp audio, no login, sent to the server's Whisper container). Cached, so reruns only do new reels. Ask Claude to sort the digest. Self-test: `--self-test` | Yes: writes `~/reel-digest/` (personal data, never commit) |
| [`add-site.sh`](add-site.sh) | Adds a new `https://<name>.example.com` site to the `nginx-proxy` container using the wildcard certificate | Yes: writes one nginx config file and reloads nginx (rolls back if the config is invalid) |

Related (installed on the VM, not in this repo): `/usr/local/bin/app-db-dumps.sh` makes the nightly database dumps ([maintenance runbook](../runbooks/maintenance.md#nightly-app-database-dumps)). `/usr/local/bin/vnc-tailscale.sh` starts/stops the VNC desktop bound to the Tailscale IP ([maintenance runbook](../runbooks/maintenance.md#vnc-desktop-tailscale-only)); `/usr/local/bin/tailscale-watchdog.sh` restarts Tailscale if it hangs (cron, every 5 min).

## `audit-homelab.sh`

```bash
bash audit-homelab.sh > ~/audit.md                # normal (masked)
bash audit-homelab.sh --show-hosts > ~/audit.md   # real domains/IPs/usernames. Never share this one
```

**What the report covers:**

1. System overview: OS, CPU, RAM/swap, top processes, GPU, key versions, pending updates.
2. System services: docker, containerd, cloudflared, cron, certbot timers, tailscaled, ssh, qemu-guest-agent, and others.
3. Proxmox guest environment: hypervisor, guest agent service **and** its virtio channel, balloon driver, disks.
4. Storage: `df`, key mount points, which disk each container's data lives on, folder sizes, stack file layout.
5. Containers: status, health, restarts, memory limits, log settings, networks, mounts, compose definitions (allowlisted), images, volumes, `.env` file list (names only).
6. Networking: listening ports mapped to containers, interfaces, routes, nginx sites, certificates, Tailscale, firewall, Cloudflare Tunnel health.
7. Security: SSH settings, remote-desktop exposure, Docker socket mounts.
8. Automation: timers, cron jobs, custom systemd units, scripts.
9. Stability: OOM kills, failed units, kernel errors.

**Safety:**

- Never opens `.env` files, token files, certificates, keys or script contents.
- Compose files are read through an allowlist (image, ports, mounts, networks, limits, env var *names*).
- All output passes one redaction filter (passwords, tokens, API keys, JWTs, private keys, URL credentials, e-mails). If the filter fails, nothing is printed.
- Masking is on by default: domain → `example.com`; public, Tailscale and link-local IPs, MACs, UUIDs and login names are replaced.
- The report file is `chmod 600`, and the script warns if it would be saved inside a git repo. Report names (`audit.md`, `audit-*.md`, `*.audit.md`, `audits/`) are gitignored.
- It sees only the VM. Proxmox host facts (ZFS pools, `qm config 100`, backup jobs) must be checked on the host.

**Before committing:** the `leak-check.sh` git hooks check every commit automatically (see below).

## `leak-check.sh`

Blocks a commit if it would publish secrets or personal data. This repo is public.

- **Checks:** lines added in the staged diff, the commit message, and file names (`.env*`, keys, `secrets/`, audit reports).
- **Rules:** private keys, known API-key formats, webhook URLs, JWTs, URL credentials, password/token values, long random strings, e-mails, LAN and Tailscale IPs, public IPv6, MACs, tailnet names, phone/SSN/card-like numbers.
- **Your own identifiers** (name, domain, e-mail, address) live outside the repo in `~/.config/homelab-docs/private-patterns` (one regex per line, `chmod 600`). If that file is missing, every commit is blocked.
- It prints only `file:line` and the rule, never the value.

Install once per clone (git hooks are not committed):

```bash
cd ~/homelab-docs
printf '#!/bin/sh\nexec "$(git rev-parse --show-toplevel)/scripts/leak-check.sh"\n' > .git/hooks/pre-commit
printf '#!/bin/sh\nexec "$(git rev-parse --show-toplevel)/scripts/leak-check.sh" --msg "$1"\n' > .git/hooks/commit-msg
chmod +x .git/hooks/pre-commit .git/hooks/commit-msg
```

Other uses: `scripts/leak-check.sh --all` scans every tracked file; `--self-test` proves the rules work. If something is a real false positive, `git commit --no-verify` skips the check.

## `add-site.sh`

```bash
bash add-site.sh <name> <host-port> [--max-body 100M] [--domain example.com] [--dry-run]
```

It checks the name is free and the port is actually listening, writes `~/docker/reverse-proxy/conf.d/<name>.conf`, validates it with `nginx -t` (deleting it again if invalid), and reloads nginx. It does **not** create the DNS record; the step-by-step guide is in the [maintenance runbook](../runbooks/maintenance.md#add-a-new-website-tailnet-only).

## `find-junk.py`

Run before any cleanup: `sudo python3 scripts/find-junk.py --plan /tmp/junk-plan.sh` (`--keep` also lists what it kept and why; `--self-test` checks its rules; `--coverage` reports any container folder missing from the protected list or compose file it doesn't read, and `verify-homelab.sh packages` fails on either).

| Tier | Meaning | What to do |
|---|---|---|
| SAFE | Rebuildable: caches, dangling images, old snap revisions | Fine to clear |
| LIKELY | A backup copy older than 30 days whose original still exists, referenced nowhere; kernels older than the newest two | Glance at it, then clear |
| CHECK | Looks unused, but the script can't know what it is | Owner decides, item by item |
| DANGER | Removing it the obvious way breaks something: a package purge that deletes live folders, asks questions first (certbot), or deletes paths held in variables | Don't; read the script |
| KEEP | Protected, mounted into a container, or named by compose, systemd, cron, a script or these docs | Leave it |

**Protected list:** `/etc/homelab/protected-paths` on the VM (path, label, why; quote paths with spaces). If any line has an unknown label or names a path that no longer exists, the script refuses to run. It stays off GitHub because it names real paths. Labels: DATA (irreplaceable), SECRET (keys, tokens, vault), CONFIG (live service config), CACHE (safe to clear). Anything on it, or under it, is never offered for deletion. Add new things the day you create them. Without the file, the script refuses to run.

**Automatic check:** `.claude/hooks/verify-stop.sh` (a Stop hook in `.claude/settings.json`) runs the containers, network and coverage checks after every Claude reply in this repo, in about 1 second. It says nothing when they pass. A new failure makes Claude fix or report it; a failure already reported is shown once per reply and never loops.

**When you add something new:** most of it is picked up on its own (new containers, nginx sites, failed services or timers). Two things aren't:

- a new data folder that isn't mounted into a container (a cron job's output, a game save): add it to the protected list yourself;
- anything verify-homelab doesn't know about yet (a new tunnel hostname, a backup, a game server): add a `check` line to its area in `verify-homelab.sh`, then break it once to see it FAIL.

The script never deletes anything. The plan file has every command commented out; uncomment only what the owner approved.

