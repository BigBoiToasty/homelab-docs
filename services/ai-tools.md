# AI & automation stack (`ai-tools`): n8n, Ollama, Stirling-PDF

> Compose project `~/docker/ai-tools` · network `server-net`.
> **In one line:** n8n runs automations, Ollama runs a local LLM on the GPU, and Stirling-PDF is a web PDF toolbox.

## Containers

| Container | Image | Ports | Memory cap | Data lives in | Notes |
|---|---|---|---|---|---|
| n8n | `docker.n8n.io/n8nio/n8n:latest` | `172.17.0.1:5678` (docker0 only, since 2026-11-03) | 1 GiB | `/docker/appdata/n8n → /home/node/.n8n` (9 MB) | Owner account set up (login required). Served at `https://n8n.example.com` (tailnet-only). |
| ollama | `ollama/ollama:latest` | `172.17.0.1:11434` (docker0 only, since 2026-11-03; n8n uses `ollama:11434`) | 3 GiB (since 2026-10-03) | `/docker/appdata/ollama` (11 GB) | Model `qwen3.5:9b` (6.6 GB; `qwen3:8b` kept as a fallback), 100 % on the GPU. `OLLAMA_KEEP_ALIVE=-1` (model stays loaded), `LLAMA_ARG_CACHE_RAM=1024` (prompt cache capped at 1 GiB). **No authentication** on its API. |
| stirling-pdf | `frooodle/s-pdf:latest` | 8081→8080 | 1 GiB | `/mnt/tank/stirling-pdf/extraConfigs → /configs` | **No login** (`DOCKER_ENABLE_SECURITY=false`). Served at `https://pdf.example.com` (tailnet-only). |

**Who can reach it:** tailnet (by domain name) and LAN (by port). Not the internet.

Game mode stops n8n, Ollama and Stirling-PDF while a game streams ([game streaming](game-streaming.md#game-mode-automatic)); n8n catches up when it starts again.

## n8n

Workflows are private and not described here. API key for edits: in Vaultwarden, copied under `~/docker/management/secrets/`.

**Gmail credential:** the Google OAuth app is published (since 2026-10-04), so the token no longer expires every 7 days. If it says "refresh token expired" anyway, reconnect it in n8n ([incident log](../runbooks/incident-log.md)).

- Backups: dumped nightly ([app dumps](../runbooks/maintenance.md#nightly-app-database-dumps)). Everything is in `/docker/appdata/n8n`: `database.sqlite` holds the workflows and `config` holds the encryption key. Without that key, saved credentials can't be decrypted after a restore.
- Published on `172.17.0.1:5678` only: nginx and scripts on the VM reach it there, the LAN can't (`127.0.0.1` would break nginx, which runs in its own container).
- Memory: the 1 GiB cap keeps a runaway workflow from starving the game servers.

## Ollama on the GPU

| | Now |
|---|---|
| Driver | NVIDIA 615.71.09 from NVIDIA's own apt repo, held with `apt-mark hold` (620 is out; moving needs a Wolf rebuild). 610.57.04 was tried 2026-12-02 for Ghost of Tsushima and didn't fix it, so it went back to 615 on 2026-12-03; rollback files for 610 are in `/root/nvidia-rollback` |
| Speed | ~53 tokens/s with `qwen3.5:9b` (thinking on: ~19 s per email) |
| GPU memory | ~6.5 of 8 GB, held permanently |
| System RAM | ~0.5–1 GB for the `llama-server` process right after a load; its prompt cache can add up to 1 GiB more (see below). Container capped at 3 GiB |
| Keep-alive | `OLLAMA_KEEP_ALIVE=-1` in `~/docker/ai-tools/docker-compose.yml` |
| Prompt cache | `LLAMA_ARG_CACHE_RAM=1024` in the same file |

**Why keep-alive is `-1`:** n8n polls Gmail every 15 minutes. Any keep-alive shorter than that unloads the model between polls, and every run then pays a 10–60 s reload. With the model always loaded, a request is answered almost instantly. The idle GPU still drops to ~15 W.

After editing the compose file, run `docker compose up -d` in `~/docker/ai-tools`. A plain restart keeps the old settings.

**If Ollama or Jellyfin won't start** with `could not select device driver "nvidia"`: the NVIDIA Container Toolkit is missing; see the 2026-09-26 entry in the [incident log](../runbooks/incident-log.md).

**Harmless kernel messages when the model loads.** Each time the model loads (for example after a VM reboot), `journalctl -k` shows a burst of `NVRM: ... Out of memory [NV_ERR_NO_MEMORY]` and `Allocation failed with big page size, retrying with default page size`. The driver couldn't get one large block of system RAM, retried with small pages and succeeded; `ollama ps` still shows `100% GPU`. Seen 2026-09-27 13:15, together with ~1 GB of cold pages moving to swap while the 5.4 GB model file was read. They are not OOM kills (`grep oom_kill /proc/vmstat` stays 0).

### Ollama prompt cache

Ollama's `llama-server` keeps a prompt cache in **system RAM** (default up to 8 GiB) even though the model is on the GPU. With keep-alive `-1` it only grows; on 2026-10-03 it reached ~5.5 GB and filled the VM. Since then `LLAMA_ARG_CACHE_RAM=1024` caps the cache at 1 GiB and the container has a 3 GiB limit. A plain `docker restart` doesn't apply compose changes; use `docker compose up -d ollama`.

## Model archive

GGUF copies of open models, kept in case they stop being available: `/mnt/tank/models`, one folder per Hugging Face repo with its `SOURCE.txt` (repo and commit), model card and license. The list, with tiers (server, desktop, archive), is [`scripts/models/models.tsv`](../scripts/models/models.tsv); [`download-models.sh`](../scripts/models/download-models.sh) fetches and verifies them. Nothing loads them from there: copy a model to the desktop's SSD to run it. `/mnt/tank` isn't in the VM backup. Until the storage move, the four newest repos sit in `/srv/steam/models-staging`.

## Stirling-PDF memory

1 GiB container limit, default Java heap (~256 MiB), heap dumps turned off (`JAVA_CUSTOM_OPTS=-XX:-HeapDumpOnOutOfMemoryError`). History: [incident log](../runbooks/incident-log.md).

## Backups

Only n8n matters here (see above). Ollama models and Stirling data can be downloaded again.
