# SafeDump

**Automated, verified, encrypted 3-2-1 database backups with straightforward restores — open-source and self-hosted.**

[![CI](https://github.com/shubhamkuswah/SafeDump/actions/workflows/ci.yml/badge.svg)](https://github.com/shubhamkuswah/SafeDump/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

SafeDump is a Docker-first backup and restore platform for teams who want reliable **PostgreSQL**, **MySQL**, **MariaDB**, **MongoDB**, **Redis**, and **SQLite** backups stored in S3-compatible object storage (MinIO or AWS S3).

---

## Screenshots

### Dashboard & System Health
![SafeDump Dashboard](docs/screenshots/dashboard.png)

### Backup Profiles (with AES-256-GCM Encryption)
![SafeDump Backup Profiles](docs/screenshots/profiles.png)

### Backups, Integrity Verification & Dry-Run Test Restores
![SafeDump Backups](docs/screenshots/backups.png)

### Backup Detail Drawer (SHA-256, Storage Key & TOC Validation)
![SafeDump Backup Detail Drawer](docs/screenshots/backup-detail.png)

### Per-User Alert Settings (Webhooks, Email & Event Toggles)
![SafeDump Alert Settings](docs/screenshots/settings.png)

### Audit Log & Retention Preview
![SafeDump Audit Log](docs/screenshots/audit.png)

---

## Features

### Implemented
- **Multi-database backups & restores:** PostgreSQL **14–17 auto-version-matched** (`pg_dump`/`pg_restore`/`psql`), MySQL, MariaDB (`mysqldump`/`mysql`), **MongoDB** (`mongodump`/`mongorestore` with mode-0600 password config & BSON archive header inspection), **Redis** (zero-dependency RESP2 `DUMP`/`PTTL` portable snapshots — works even when `--rdb` replication is disabled), and **SQLite** (online backup API + `PRAGMA integrity_check` + atomic restore)
- **Automatic & scheduled dry-run verification:** Per-profile **Auto-verify** (enabled by default) validates backups right after creation, plus optional **scheduled dry-run verification** (`verify_schedule_cron`) running in `safedump-worker` against either the archive or a configured scratch database target
- **Observability & dead-man's switch:** Zero-dependency Prometheus `/metrics` endpoint (with optional `METRICS_TOKEN` auth and ready-to-import [grafana-dashboard.json](docs/grafana-dashboard.json)) plus encrypted per-profile **Healthchecks.io / Uptime Kuma** push heartbeat URLs
- **Scoped API tokens:** Generate revocable `sfd_…` bearer tokens in **Settings** (SHA-256 hashed at rest, shown once, least-privilege scopes like `backups:write` and `metrics:read`) for CI/CD pre-deploy backups
- **Audit log & retention controls:** Persistent `/audit` timeline with **CSV/JSON export**, plus a **Retention Preview** modal with one-click **Run cleanup now**
- **Multi-destination 3-2-1 storage & S3 Object Lock:** Configure AWS S3, Cloudflare R2, Backblaze B2, or MinIO buckets in **Settings** (Fernet-encrypted creds, masked previews, connection test), assign primary + secondary off-site mirrors per profile, and enable **immutable S3 Object Lock** (`GOVERNANCE` / `COMPLIANCE`) — locked backups cannot be deleted early by users or retention cleanup
- **Zero-downtime encryption key rotation (`SFDENC02`):** Configure `ENCRYPTION_KEYS="k2:<new>,k1:<old>"` to read legacy `SFDENC01` / `k1` archives while encrypting new backups with `SFDENC02` / `k2`, plus one-click **Re-encrypt credentials** in **Settings**
- **Alembic migrations:** Versioned database migrations (`0001`–`0007`) alongside zero-friction startup bootstrap
- **S3-compatible storage:** Local MinIO via `cgr.dev/chainguard/minio` (default Docker profile) or AWS S3 / S3-compatible providers
- **Streaming dump-level encryption:** Optional per-profile **AES-256-GCM** chunked authenticated encryption (`SFDENC01`, HKDF-SHA256 per-file keys, constant ~64 KiB RAM overhead, on-the-fly decrypted downloads with `?raw=true` option)
- **Dry-run / test-restore verification:** One-click structural archive validation, plus optional live scratch-DB test restore with table/collection count checks and safety guardrails
- **Per-user failure alerts (UI + `.env` fallback):** Configure Slack, Discord, or custom JSON webhooks (Fernet-encrypted at rest, masked previews) and email recipients per account in **Settings**, with per-event toggles (`backup`, `restore`, `verify/dry-run`) and **Send test alert**
- **Streaming I/O & SHA-256 integrity:** Chunked gzip compression/decompression, streamed downloads, automatic SHA-256 checksum recorded on backup, and on-demand `Verify` (`POST /api/backups/{id}/verify`)
- **Scheduled backups & retention:** Cron presets or custom expressions, pause/resume schedules, and daily automatic retention cleanup
- **Credential security:** Fernet authenticated encryption for stored database credentials, transient encrypted restore passwords cleared after completion, and `MYSQL_PWD` env-based auth (no CLI password arguments)
- **Web UI & REST API:** React + Vite 7 UI, JWT auth, server-side backup search/filtering/pagination, inline notes, profile cloning, connection testing, restore history, and authenticated system health monitoring
- **Dedicated background worker & multi-worker scaling:** `safedump-worker` runs cron scheduling (single leader via PostgreSQL advisory lock), daily retention cleanup, and queued backup/restore execution (`SELECT ... FOR UPDATE SKIP LOCKED`), allowing `safedump-api` to scale safely to multiple workers (`--workers 2` in prod) with no Redis/Celery required

### Roadmap
- Ephemeral Docker container auto-provisioning for zero-config live test restores (opt-in sidecar)

---

## Supported Databases

| Database   | Status                       |
| ---------- | ---------------------------- |
| PostgreSQL | Supported (14–17 auto-match) |
| MySQL      | Supported                    |
| MariaDB    | Supported                    |
| MongoDB    | Supported                    |
| Redis      | Supported (DUMP/PTTL RESP2)  |
| SQLite     | Supported (online backup + integrity_check) |

---

## Architecture

```text
┌──────────────────┐
│   React Web UI   │  (Dev server / Nginx in prod)
└────────┬─────────┘
         │ HTTP / JWT
┌────────▼─────────┐      ┌────────────────────────┐
│   FastAPI API    │      │   safedump-worker      │
│  (--workers N)   │      │  Advisory-lock leader  │
└────────┬─────────┘      │  + SKIP LOCKED runner  │
         │                └───────────┬────────────┘
         └────────────┬───────────────┘
                      │
         ┌────────────▼───┐  ┌──────────────┐
         │   PostgreSQL   │  │ MinIO / S3   │
         │ Metadata/Queue │  │ Dump Storage │
         └────────────────┘  └──────────────┘
```

> **Scaling note:** API containers run with `RUN_SCHEDULER_IN_API=false` and are completely stateless, so you can scale `--workers` or replicas freely. You can also run multiple `safedump-worker` replicas: PostgreSQL `FOR UPDATE SKIP LOCKED` prevents duplicate job execution and `pg_try_advisory_lock` elects a single scheduler/retention leader. For standalone single-process development, leave `RUN_SCHEDULER_IN_API=true`.

---

## Quick Start

### Prerequisites
- Docker & Docker Compose v2

### 1. Configure Environment

```bash
cp .env.example .env
```

Optional: verify your environment with `./setup-check.sh`.

### 2. Start with Local MinIO Storage (Default)

```bash
docker compose --profile minio up -d --build
```

### Access

- **Web UI:** http://localhost:4100
- **API Docs (Swagger):** http://localhost:8000/docs
- **MinIO Console:** http://localhost:9011 (`minioadmin` / `minioadmin123`)

### First Backup

1. Register an account at http://localhost:4100 (minimum 8-character password).
2. Create a backup profile with your database credentials and test the connection.
   - To reach a database running on your host machine from Docker, use **`host.docker.internal`** as the host.
3. Click **Create Backup** on the Backups page (or configure a cron schedule).
4. Use **Verify** to validate the stored SHA-256 checksum, **Download** to stream the dump locally, or **Restore** to restore into any target database.

---

## Configuration

All configuration is via `.env` (see [.env.example](.env.example)).

### Failure Alerts (Optional)

Set a Slack, Discord, or generic webhook URL and/or SMTP settings in `.env`:

```env
ALERT_WEBHOOK_URL=https://hooks.slack.com/services/...
ALERT_EMAIL_TO=ops@example.com
SMTP_HOST=smtp.example.com
SMTP_PORT=587
SMTP_USERNAME=
SMTP_PASSWORD=
SMTP_FROM=safedump@example.com
SMTP_USE_TLS=true
```

Restart `api` and click **Send Test Alert** on the Dashboard to verify delivery.

### Using AWS S3 (or S3-compatible storage)

```env
STORAGE_PROVIDER=s3
S3_ENDPOINT=s3.amazonaws.com
S3_ACCESS_KEY=your-access-key-id
S3_SECRET_KEY=your-secret-access-key
S3_BUCKET=your-bucket-name
S3_USE_SSL=true
```

Start without MinIO:

```bash
docker compose up -d --build
```

> `S3_*` variables override `MINIO_*` variables when set. Legacy `MINIO_*` settings continue to work for backward compatibility.

### Production Deployment

Use the production Compose override (sets `APP_ENV=production`, disables `--reload`, builds a static Nginx frontend, runs `api` with `--workers 2`, and starts the dedicated `worker` container):

```bash
# Generate required secrets
openssl rand -hex 32
python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"

# Set APP_ENV=production, SECRET_KEY, ENCRYPTION_KEY, strong DB passwords, and CORS_ORIGINS in .env
docker compose -f docker-compose.yml -f docker-compose.prod.yml --profile minio up -d --build
```

For schema upgrades on existing production deployments:

```bash
docker compose exec api alembic upgrade head
```

---

## Upgrading from `0.1.0`

- Existing Base64-encoded profile credentials continue to decrypt automatically, but **re-save each profile** to upgrade it to Fernet encryption.
- Existing backups without a checksum can be verified once to record a baseline SHA-256 checksum.
- Default database/container names changed from `restoredb` to `safedump`. Keep your existing `POSTGRES_DB` / `POSTGRES_USER` / `POSTGRES_PASSWORD` values in `.env` if upgrading in place.

---

## Development & Testing

See [CONTRIBUTING.md](CONTRIBUTING.md) for local setup, linting (`ruff`), testing (`pytest`), Alembic migrations, and pull request guidelines.

---

## Security

See [SECURITY.md](SECURITY.md) for responsible disclosure instructions and production hardening tips.

---

## License

MIT License — see [LICENSE](LICENSE).
