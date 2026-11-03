# Supabase (`supabase`): backend platform

> Compose project `~/docker/supabase-service` (the official self-host repo) · network `supabase_default` · last verified 2026-09-25.
> **In one line:** a self-hosted Firebase alternative (Postgres database, auth, REST API, storage, realtime) used as the backend for the Mush app. The database is dumped nightly (since 2026-10-04).

## Containers

| Container | Image | Ports | Data lives in |
|---|---|---|---|
| supabase-db | `supabase/postgres:17.6.1.136` | internal 5432 | `volumes/db/data` (**the database**), init SQL files, volume `supabase_db-config` |
| supabase-pooler | `supabase/supavisor:2.9.5` | 5432, 6543 on `127.0.0.1` only (since 2026-11-03; the site uses the API, not these) | `volumes/pooler/pooler.exs` |
| supabase-kong | `kong/kong:3.9.1` | 8000, 8443 | `volumes/api/kong.yml` (API gateway) |
| supabase-auth | `supabase/gotrue:v2.189.0` | internal | — |
| supabase-rest | `postgrest/postgrest:v14.12` | internal 3000 | — |
| realtime-dev.supabase-realtime | `supabase/realtime:v2.102.3` | internal | — |
| supabase-storage | `supabase/storage-api:v1.60.4` | internal 5000 | `volumes/storage` (uploaded files) |
| supabase-imgproxy | `darthsim/imgproxy:v3.30.1` | internal 8080 | `volumes/storage` (shared) |
| supabase-meta | `supabase/postgres-meta:v0.96.6` | internal 8080 | — |
| supabase-edge-functions | `supabase/edge-runtime:v1.74.0` | internal | `volumes/functions`, volume `supabase_deno-cache` |
| supabase-studio | `supabase/studio:latest` | `127.0.0.1:3002` only | `volumes/functions` (ro), `volumes/snippets` |

All paths are relative to `~/docker/supabase-service/` (68 MB, on the boot disk). Versions are pinned (good for repeatable rebuilds). No memory limits are set; the whole stack uses ~0.9 GiB.

## Who can reach it

| Part | Reachable from |
|---|---|
| API (Kong) at `https://supabase.example.com` | **Internet** via Cloudflare Tunnel since 2026-10-11, only `/auth/v1/`, `/rest/v1/`, `/storage/v1/`, `/realtime/v1/` (anything else 404). Returns 401 without an API key. Sign-ups require Cloudflare Turnstile (`GOTRUE_SECURITY_CAPTCHA_*`) |
| Kong direct on 8000/8443 | LAN + tailnet |
| Postgres pooler on 5432/6543 | the VM only (SSH tunnel for a database client) |
| Studio (admin UI) | Tailnet: `https://studio.example.com` (since 2026-10-11; DNS-only A record to the Tailscale IP → nginx → Kong `/`, login = `DASHBOARD_USERNAME`/`DASHBOARD_PASSWORD` in `~/docker/supabase-service/.env`). Also `127.0.0.1:3002` on the server itself |

## Mush's database

Tables `binders`, `binder_slots` and `profiles`, all with row-level security: each user reads and writes only their own rows. Deleting a binder deletes its slots in the database (`ON DELETE CASCADE`).

| Function | Who | What |
|---|---|---|
| `get_shared_binder`, `get_shared_binder_slots`, `search_shared_binder` | anyone with a share token | Read-only view of a shared binder |
| `move_card` (2026-10-12) | signed-in users, own binders only | Move or swap a card in one all-or-nothing step |

Storage bucket `binder-backgrounds`: users may write only inside their own folder (named after their user ID); policy added by the owner 2026-10-12. SQL for database changes is kept in the Mush repo under `supabase/` and run in Studio's SQL Editor; there is no migration tool.

## Secrets

`~/docker/supabase-service/.env` holds ~20 secret values (JWT secret, anon/service keys, Postgres password, dashboard password). It is mode `644`, which was left as is on purpose (only root and the owner log in; see [security finding 7](../architecture/networking-and-security.md#6-security-posture)). The restored database only works with the **same** `.env`, so escrow it with the backups.

## Backup

Dumped nightly with `pg_dumpall -U supabase_admin` ([app dumps](../runbooks/maintenance.md#nightly-app-database-dumps)); `postgres` isn't a superuser in Supabase.

File storage (`volumes/storage`) isn't in the dump but is covered by the nightly VM backup.
