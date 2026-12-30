# Contributing to SafeDump

Thank you for your interest in contributing to SafeDump! Contributions—bug fixes, tests, docs, and well-scoped features—are welcome.

## Local Development Setup

### Prerequisites

- Docker & Docker Compose v2
- Python 3.12+ (optional, for running backend tests/lint locally)
- Node.js 22+ (optional, for frontend builds locally)

### Run with Docker Compose

```bash
cp .env.example .env
docker compose --profile minio up -d --build
```

- Web UI: http://localhost:4100
- API Docs: http://localhost:8000/docs
- MinIO Console: http://localhost:9011 (`minioadmin` / `minioadmin123`)

### Running Backend Checks

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
ruff check app tests
pytest -v
```

### Running Frontend Build

```bash
cd frontend
npm ci
npm run build
```

### Database Migrations (Alembic)

Create a new migration after changing SQLAlchemy models in `backend/app/models.py`:

```bash
cd backend
alembic revision --autogenerate -m "describe your change"
alembic upgrade head
```

## Pull Request Guidelines

1. Fork the repository and create a branch from `main`.
2. Keep changes focused and include tests for new behavior or bug fixes.
3. Update `README.md` or `.env.example` if you add or change configuration options.
4. Ensure CI passes (`ruff`, `pytest`, frontend build, and Docker Compose validation).
5. Avoid committing secrets, `.env` files, or sample database dumps.

## Reporting Bugs & Suggesting Features

Use the GitHub issue templates for bug reports and feature requests. For security issues, please follow [SECURITY.md](SECURITY.md) instead of opening a public issue.
