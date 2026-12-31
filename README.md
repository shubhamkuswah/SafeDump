# SafeDump

**Automated, verified database backups with straightforward restores — open-source and self-hosted.**

[![CI](https://github.com/shubhamkuswah/SafeDump/actions/workflows/ci.yml/badge.svg)](https://github.com/shubhamkuswah/SafeDump/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

SafeDump is a Docker-first backup and restore platform for teams who want reliable **PostgreSQL**, **MySQL**, and **MariaDB** backups stored in S3-compatible object storage (MinIO or AWS S3).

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

---

## Features

### Implemented
- **Multi-database backups & restores:** PostgreSQL **14–17 auto-version-matched** (`pg_dump`/`pg_restore`/`psql`), MySQL, and MariaDB (`mysqldump`/`mysql`)
- **Automatic post-backup dry-run verification:** Per-profile **Auto-verify** (enabled by default) automatically validates SHA-256 checksum, decryption, decompression, and archive structure (`pg_restore --list` or SQL sanity check) right after every manual or scheduled backup, alerting on failure
- **S3-compatible storage:** Local MinIO via `cgr.dev/chainguard/minio` (default Docker profile) or AWS S3 / S3-compatible providers
- **Streaming dump-level encryption:** Optional per-profile **AES-256-GCM** chunked authenticated encryption (`SFDENC01`, HKDF-SHA256 per-file keys, constant ~64 KiB RAM overhead, on-the-fly decrypted downloads with `?raw=true` option)
- **Dry-run / test-restore verification:** One-click structural archive validation (`pg_restore --list` TOC parsing for PostgreSQL, streaming SQL structure & completion checks for MySQL/MariaDB), plus optional live scratch-DB test restore with table count check and safety guardrails
- **Failure alerts:** Slack, Discord, and generic JSON webhooks (`ALERT_WEBHOOK_URL`) plus SMTP email (`SMTP_*` / `ALERT_EMAIL_TO`) triggered on backup, restore, verify, or dry-run failures — with a **Send Test Alert** button on the Dashboard
- **Streaming I/O & SHA-256 integrity:** Chunked gzip compression/decompression, streamed downloads, automatic SHA-256 checksum recorded on backup, and on-demand `Verify` (`POST /api/backups/{id}/verify`)
- **Scheduled backups & retention:** Cron presets or custom expressions, pause/resume schedules, and daily automatic retention cleanup
- **Credential security:** Fernet authenticated encryption for stored database credentials, transient encrypted restore passwords cleared after completion, and `MYSQL_PWD` env-based auth (no CLI password arguments)
- **Web UI & REST API:** React + Vite 7 UI, JWT auth, server-side backup search/filtering/pagination, inline notes, profile cloning, connection testing, restore history, and authenticated system health monitoring
- **Alembic migrations:** Versioned database migrations (`0001_initial_schema`, `0002_v030_features`) alongside zero-friction startup bootstrap

### Roadmap
- Dedicated background worker container (currently APScheduler runs in-process inside the API container)
- Automated scheduled dry-run restores in ephemeral database containers
- Per-user alert channel configuration in the UI

---

## Supported Databases

| Database   | Status       |
| ---------- | ------------ |
| PostgreSQL | Supported    |
| MySQL      | Supported    |
| MariaDB    | Supported    |

---

## Architecture

```text
┌──────────────────┐
│   React Web UI   │  (Dev server / Nginx in prod)
└────────┬─────────┘
         │ HTTP / JWT
┌────────▼─────────┐
│   FastAPI API    │  + in-process APScheduler
│  & Job Runners   │  (keep --workers 1)
└───┬──────────┬───┘
    │          │
┌───▼───┐  ┌───▼──────────┐
│Postgres│  │ MinIO / S3   │
│Metadata│  │ Dump Storage │
└────────┘  └──────────────┘
```

> **Scaling note:** Because APScheduler runs inside the FastAPI process, run a single API worker (`--workers 1`) to avoid duplicate scheduled backups.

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

Use the production Compose override (sets `APP_ENV=production`, disables `--reload`, builds a static Nginx frontend, and pins `--workers 1`):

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
