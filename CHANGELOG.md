# Changelog

All notable changes to SafeDump will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [0.9.0] - 2026-12-31

### Added
- **Multi-destination 3-2-1 storage (`storage_destinations`):** Added encrypted per-user S3-compatible destination management (`GET/POST/PUT/DELETE /api/destinations`, `POST /api/destinations/{id}/test`) supporting AWS S3, Cloudflare R2, Backblaze B2, MinIO, and custom endpoints (Alembic revision `0007_v090_features`). Profiles can choose a primary destination and optional secondary off-site mirror; `safedump-worker` mirrors backups automatically and alerts if secondary replication fails (also exposed as `safedump_backup_replicas_failed` in `/metrics`).
- **S3 Object Lock / immutable backups:** Destinations support optional `GOVERNANCE` / `COMPLIANCE` retention locks (`object_lock_days`). Backups store `object_lock_until` and `object_lock_mode`, show a **Locked** badge in the UI, are skipped automatically by retention preview & cleanup, and return `409 Conflict` on early backup/profile deletion attempts.
- **Zero-downtime encryption key rotation (`SFDENC02` keyring):** Added `backend/app/services/keyring.py` and `ENCRYPTION_KEYS="k2:<new>,k1:<old>"` support across both Fernet credentials (`enc2:<kid>:…`) and streaming AES-256-GCM archives (`SFDENC02`), remaining 100% backward compatible with `SFDENC01`, `enc:`, and legacy Base64 rows. Added `GET /api/security/keyring`, `POST /api/security/reencrypt-credentials`, and an **Encryption Keyring** panel in **Settings**.

## [0.8.0] - 2026-12-31

### Added
- **Prometheus `/metrics` & Grafana dashboard:** Added zero-dependency `GET /metrics` exposition endpoint (`backend/app/routers/metrics.py`) with optional `METRICS_TOKEN` bearer auth (plus JWT / `metrics:read` API token support), exporting backup/restore status counts, queue depth, stored bytes, profile freshness timestamps, size, and dry-run pass state. Shipped ready-to-import `docs/grafana-dashboard.json`.
- **Healthchecks.io / Uptime Kuma dead-man's switch:** Added Fernet-encrypted per-profile `heartbeat_url_encrypted` (`backend/app/services/heartbeat_service.py`, Alembic revision `0006_v080_features`) with masked preview, Healthchecks `/fail` and Uptime Kuma `?status=down` adaptation, and automatic pings from `safedump-worker` after backup completion or failure.
- **Scoped API tokens (`sfd_…`):** Added `api_tokens` table (SHA-256 hashed at rest, plaintext returned once, optional expiry, instant revocation, `last_used_at` tracking), `POST/GET/DELETE /api/tokens`, least-privilege scope enforcement (`backups:read`, `backups:write`, `profiles:read`, `profiles:write`, `restores:write`, `audit:read`, `metrics:read`), and an **API Tokens** management panel in **Settings**.
- **Manual retention cleanup:** Added `POST /api/backups/retention-cleanup` and a confirmed **Run cleanup now** button inside the Retention Preview modal on **Backups**, recording deletions in the audit log.
- **Audit log CSV/JSON export:** Added `GET /api/audit/export?format=csv|json` with formula-injection neutralization and **Export CSV** / **Export JSON** buttons on `/audit`.

## [0.7.0] - 2026-12-31

### Added
- **Redis & SQLite database adapters (zero new dependencies):**
  - `backend/app/services/redis_helper.py`: Pure-stdlib RESP2 client exporting portable `safedump-redis-v1` `DUMP`/`PTTL` JSON snapshots (compatible with local Redis, Valkey, and managed Redis where `--rdb` replication is disabled), with structural snapshot validation and `RESTORE ... REPLACE` restores.
  - `backend/app/services/sqlite_helper.py`: Uses Python's `sqlite3` online backup API (safe under WAL/concurrent writes), `PRAGMA integrity_check` dry-run validation, and atomic temp-file + `os.replace` restores.
  - Added `REDIS` and `SQLITE` enum values (Alembic revision `0005_v070_features` + idempotent startup migration), profile/restore UI support, and `.db-chip` badges.
- **Automated scheduled dry-run verification:** Added per-profile `verify_schedule_cron` and optional scratch-DB live restore target fields (with Fernet-encrypted password) to `BackupProfile`. `safedump-worker` reconciles `verify_profile_{id}` cron jobs automatically, executes `execute_scheduled_verify`, logs results to the audit log, fires `verify_failure` alerts on failure, and exposes `next_scheduled_verifications` on `/api/dashboard/stats`.
- **Audit log (`/audit`):** Added `audit_logs` table, `audit_service.py`, paginated `GET /api/audit` endpoint (with resource/action/search filters), and a new **Audit Log** page + sidebar link recording profile mutations, manual backups, checksum/dry-run/scheduled verifications, restores, alert setting updates, and retention cleanups.
- **Retention cleanup preview:** Extracted shared `get_retention_candidates()` logic into `retention_service.py`, added read-only `GET /api/backups/retention-preview` and `GET /api/profiles/{id}/retention-preview` endpoints, and added a **Retention preview** modal on the Backups page.
- **Refreshed documentation screenshots:** Re-captured `docs/screenshots/dashboard.png` (showing the new `Queue` chip) and added `docs/screenshots/audit.png`.

## [0.6.0] - 2026-12-31

### Added
- **Dedicated background worker container (`safedump-worker`):** Extracted job execution, cron scheduling, and daily retention cleanup into `python -m app.worker` backed by PostgreSQL — zero new dependencies or brokers (no Redis/Celery).
- **PostgreSQL-safe job queue (`backend/app/services/job_runner.py`):** Claims pending backup and restore jobs atomically with `SELECT ... FOR UPDATE SKIP LOCKED`, preventing duplicate execution across concurrent worker replicas.
- **Advisory-lock leader election & schedule sync:** Multiple worker replicas elect a single scheduler/retention leader via `pg_try_advisory_lock`, and the leader reconciles cron schedules from PostgreSQL every `WORKER_SCHEDULE_SYNC_SECONDS` (default `10s`) with no IPC required.
- **Worker health & queue observability:** Added a heartbeat file healthcheck on `safedump-worker`, reported `worker` mode/pending/running job counts from `GET /api/health`, and added a `Queue` chip to the System Health strip.

### Changed
- Set `RUN_SCHEDULER_IN_API=false` on the `api` service in `docker-compose.yml` and scaled `docker-compose.prod.yml` to `--workers 2` (kept `RUN_SCHEDULER_IN_API=true` default for standalone dev).
- Computed `next_scheduled_backups` in `GET /api/dashboard/stats` directly from cron expressions so dashboard stats are stateless across API workers.
- Deferred `scheduler_service` imports in `profiles.py` to `RUN_SCHEDULER_IN_API=true` paths so API workers never spawn an idle APScheduler thread.

## [0.5.0] - 2026-12-31

### Added
- **MongoDB support (`mongodump` / `mongorestore` / `pymongo`):** Copied `mongodump` and `mongorestore` from official `mongo:8` in `backend/Dockerfile`, added `mongo_helper.py` with mode-0600 temporary YAML password configs (no CLI passwords), `authSource` auto-fallback, BSON archive prelude validation (`parse_mongo_archive_summary`), namespace-remapped restores (`--nsFrom`/`--nsTo`), live scratch-DB dry-run collection counts, and MongoDB support across the UI (`Mongo` chip, default port `27017`).
- **Per-user alert settings in the UI (`/settings`):** Added `user_alert_settings` table (Alembic revision `0004_mongodb_and_user_alerts`), Fernet-encrypted webhook URLs with masked previews, email recipient overrides (with global `.env` fallback), per-event trigger toggles (`backup_failure`, `restore_failure`, `verify_failure`), `GET/PUT /api/alerts/settings`, and a new **Alert Settings** page + sidebar link.

## [0.4.0] - 2026-12-31

### Added
- **Multi-version PostgreSQL client support (PG 14–17):** Installed `postgresql-client-{14,15,16,17}` in `backend/Dockerfile` and added `pg_client.py` to auto-detect the remote server version and select the matching (or nearest newer) `pg_dump`, `pg_restore`, and `psql` binary. Reported detected version & client in `test-connection` and exposed `pg_clients` in `/api/health` and the System Health panel.
- **Automatic post-backup dry-run verification:** Added per-profile `auto_verify` (default `true`, Alembic revision `0003_auto_verify`) plus UI toggle and badge. Manual and scheduled backups automatically verify SHA-256 checksum, decryption, decompression, and archive structure upon completion, firing failure alerts if validation fails.
- **GHCR container publishing workflow:** Added `.github/workflows/release.yml` to build and publish `ghcr.io/shubhamkuswah/safedump-api` and `ghcr.io/shubhamkuswah/safedump-frontend` on version tags.

### Changed
- Grouped Dependabot minor/patch updates and ignored coupled major bumps (`react`/`react-dom`, `vite`/`@vitejs/plugin-react`) to prevent broken single-package PRs.

## [0.3.0] - 2026-12-30

### Added
- **Streaming dump-level encryption at rest (`AES-256-GCM`):** Custom chunked `SFDENC01` archive format with HKDF-SHA256 per-file keys, authenticated chunk ordering/finalization, constant ~64 KiB RAM overhead, on-the-fly decrypted downloads (`?raw=true` for ciphertext), and encryption toggle in the Profiles UI.
- **Dry-run / test-restore verification (`POST /api/backups/{id}/dry-run`):** Zero-config structural archive validation (`pg_restore --list` TOC parsing for PostgreSQL, streaming SQL structure & completion check for MySQL/MariaDB), optional live scratch-DB test restore with table count check (with safety guardrail preventing targeting the source DB), `dry_run_status`/`dry_run_at`/`dry_run_details` columns, Alembic revision `0002_v030_features`, and **Dry Run** UI action.
- **Failure alerts (stdlib only, zero new deps):** Slack, Discord, and generic JSON webhooks (`ALERT_WEBHOOK_URL`) plus SMTP email (`SMTP_*` / `ALERT_EMAIL_TO`), wired into manual/scheduled backup, restore, verify, and dry-run failures. Added `/api/alerts/status`, `/api/alerts/test`, and a Dashboard **Failure Alerts** card.
- **README screenshots:** Captured live screenshots of Dashboard, Profiles, and Backups.

### Fixed
- Fixed Pydantic v2 `bool_parsing` startup crash when `S3_USE_SSL` is passed as an empty string (`""`) from Docker Compose.
- Switched MinIO image in `docker-compose.yml` from removed Docker Hub `minio/minio` to `cgr.dev/chainguard/minio:latest` with a TCP healthcheck.

## [0.2.0] - 2026-12-30

### Added
- Fernet authenticated encryption for stored database credentials (`ENCRYPTION_KEY`), with legacy Base64 read fallback.
- Streaming SHA-256 backup checksums recorded during backup creation and on-demand verification endpoint (`POST /api/backups/{id}/verify`) plus Verify button in UI.
- Server-side search, status, and profile filtering on `GET /api/backups`.
- Alembic migration configuration and initial schema revision (`0001_initial_schema`).
- Multi-stage production `frontend/Dockerfile` (Nginx) and `docker-compose.prod.yml`.
- Backend `pytest` test suite, `ruff` configuration, GitHub Actions CI workflow, and Dependabot config.
- Open-source repository files (`LICENSE`, `CONTRIBUTING.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md`, issue and PR templates).

### Changed
- Migrated frontend from deprecated Create React App (`react-scripts`) to Vite 7 and upgraded `axios` and `react-router-dom` (`npm audit`: 0 vulnerabilities).
- Replaced `python-jose` with `PyJWT` and upgraded `fastapi`, `cryptography`, `python-multipart`, and `python-dotenv` (`pip-audit`: 0 vulnerabilities).
- Standardized API port to `8000`, frontend port to `4100`, and container/database defaults from `restoredb` to `safedump`.
- Replaced in-memory buffering of downloads and gzip decompression with chunked streaming.
- Moved database passwords out of MySQL/MariaDB CLI arguments into `MYSQL_PWD` and made TLS configurable via `MYSQL_SSL`.
- Restore target passwords are now encrypted transiently while queued and cleared after execution.
- Detailed `GET /api/health` endpoint now requires authentication; public `GET /health` remains available for container liveness checks.
- Updated `PATCH /api/backups/{id}/notes` to accept a JSON request body.
- Added `401` Axios response interceptor to redirect expired sessions to `/login`.
- Replaced deprecated `datetime.utcnow()` and Pydantic v1 `Config` classes.
- Added `extra_hosts` (`host.docker.internal`) to `docker-compose.yml` and updated UI guidance.

### Fixed
- Fixed `Dashboard.js` crash caused by calling `.slice()` on paginated `/api/backups` response.
- Fixed `Restores.js` status badge casing mismatch (backend lowercase enums vs. frontend uppercase checks).
- Fixed background backup and restore tasks reusing closed request-scoped database sessions.
- Fixed `pg_restore` error parsing so real errors are no longer masked when warnings are also present.
- Fixed deleting a profile with existing backups failing due to missing cascade deletes.
- Fixed updating a paused profile's cron schedule unintentionally re-enabling the scheduled job.
- Fixed `test-connection` dropping `os.environ` (`PATH`) for `psql` and enabled testing saved credentials when editing a profile.
- Fixed `docker-compose.yml` dropping `CORS_ORIGINS`, `MINIO_EXTERNAL_URL`, and separate S3 credential vars.
- Fixed concurrent restore temp file collisions by scoping temp filenames per restore ID.

## [0.1.0] - 2025-12-30

### Added
- Initial MVP with FastAPI backend, React frontend, PostgreSQL/MySQL/MariaDB backup and restore, MinIO/S3 storage, cron scheduling, retention cleanup, pagination, and system health dashboard.
