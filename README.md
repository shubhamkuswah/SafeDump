# safedump 🛡️

**Automated, verified database backups with painless restores — open-source and self-hosted.**

SafeDump is an opinionated backup & restore platform for small teams and startups who want **reliable database backups that actually restore**.

Backups are useless if you can't restore them. SafeDump is built with a **restore-first mindset**.

---

## Why SafeDump?

Most teams:

- Set up backups once and forget them
- Never test restores
- Have no alerts when backups fail
- Misconfigure retention and storage

SafeDump solves this by providing:

- Automated backups with sane defaults
- Easy, explicit restores
- Backup verification
- Retention policies
- Failure alerts

> If your database disappeared right now, SafeDump helps you restore it in minutes — not hours.

---

## Features

### Core

- ✅ Automated scheduled backups
- ✅ PostgreSQL & MySQL support
- ✅ S3-compatible storage (AWS S3, MinIO, etc.)
- ✅ Compression & optional encryption
- ✅ Retention policies
- ✅ Restore to same or new database
- ✅ Backup verification
- ✅ Failure alerts (Email & Slack)
- ✅ Self-hosted & Docker-first

### Restore-First Design

- Explicit restore actions
- Dry-run validation
- Restore logs & status tracking
- Backup integrity verification

---

## Supported Databases

| Database   | Status       |
| ---------- | ------------ |
| PostgreSQL | ✅ Supported |
| MySQL      | ✅ Supported |
| MariaDB    | ✅ Supported |

> Other databases may be added later. The focus is reliability, not breadth.

---

## Architecture Overview

```
┌───────────────┐
│ Web UI        │
│ (Minimal UI)  │
└───────┬───────┘
        │
┌───────▼───────┐
│ API Service   │ FastAPI
└───────┬───────┘
        │
┌───────▼──────────┐
│ Worker Service   │ Backup / Restore Jobs
└───────┬──────────┘
        │
┌───────▼───────┐
│ Storage Layer │ S3 / MinIO
└───────────────┘
```

Everything runs using **Docker Compose**.

---

## Quick Start

### Prerequisites

- Docker & Docker Compose

### Start the Application

```bash
# 1. Copy environment file
cp .env.example .env

# 2. Start all services (uses MinIO by default)
docker-compose --profile minio up -d --build
```

**For AWS S3:** Edit `.env` and set `STORAGE_PROVIDER=s3`, then run `docker-compose up -d --build` (no MinIO)

### Access

- **Web UI**: http://localhost:4000
- **API Docs**: http://localhost:8000/docs
- **MinIO Console**: http://localhost:9011 (minioadmin / minioadmin123)

### First Backup

1. Register an account at http://localhost:4000
2. Create a backup profile (database credentials)
3. Click "Create Backup" to run your first backup
4. Restore to any target database when needed

---

## Configuration

Configuration is done via `.env` file:

### Using MinIO (Default - Local Storage)

```env
# Storage Provider
STORAGE_PROVIDER=minio

# Database
POSTGRES_DB=restoredb
POSTGRES_USER=restoredb
POSTGRES_PASSWORD=restoredb123

# MinIO Storage
MINIO_ROOT_USER=minioadmin
MINIO_ROOT_PASSWORD=minioadmin123
MINIO_EXTERNAL_URL=http://localhost:9010
MINIO_BUCKET=backups

# Security (change in production!)
SECRET_KEY=your-secret-key-here

# CORS - Allowed frontend origins (comma-separated)
CORS_ORIGINS=http://localhost:4000
```

Start with: `docker-compose --profile minio up -d --build`

### Using AWS S3

```env
# Storage Provider
STORAGE_PROVIDER=s3

# Database
POSTGRES_DB=restoredb
POSTGRES_USER=restoredb
POSTGRES_PASSWORD=restoredb123

# AWS S3 Storage
MINIO_ENDPOINT=s3.amazonaws.com
MINIO_ACCESS_KEY=your-aws-access-key-id
MINIO_SECRET_KEY=your-aws-secret-access-key
MINIO_BUCKET=your-s3-bucket-name
MINIO_USE_SSL=true

# Security (change in production!)
SECRET_KEY=your-secret-key-here

# CORS - Allowed frontend origins (comma-separated)
CORS_ORIGINS=http://localhost:4000,https://yourdomain.com
```

Create S3 bucket first: `aws s3 mb s3://your-bucket-name`

Start with: `docker-compose up -d --build` (MinIO container won't start)

**No code or docker-compose changes needed!** Just update `.env` and restart.

Generate a secure key: `openssl rand -hex 32`

### Production Deployment Notes

When deploying to production:

1. **Update CORS_ORIGINS** with your actual frontend URL(s):

   ```env
   CORS_ORIGINS=https://backup.yourdomain.com,https://www.yourdomain.com
   ```

2. **Generate a secure SECRET_KEY**:

   ```bash
   openssl rand -hex 32
   ```

3. **Use strong database passwords** (replace default values)

4. **Set proper MINIO_EXTERNAL_URL** for your deployment (if using MinIO)

---

## License

MIT License. Free to use, modify, and distribute.

---

## Final Note

> Backups that don't restore are just expensive lies.
>
> SafeDump exists to fix that.
