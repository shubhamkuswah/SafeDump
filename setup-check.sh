#!/usr/bin/env bash
set -euo pipefail

echo "SafeDump - Setup Verification"
echo "============================="
echo ""

# Check Docker
if ! command -v docker &> /dev/null; then
    echo "[FAIL] Docker is not installed"
    exit 1
else
    echo "[OK]   Docker is installed"
fi

# Check Docker Compose (v2 plugin or legacy binary)
if docker compose version &> /dev/null; then
    COMPOSE_CMD="docker compose"
    echo "[OK]   Docker Compose v2 is available"
elif command -v docker-compose &> /dev/null; then
    COMPOSE_CMD="docker-compose"
    echo "[OK]   docker-compose is available"
else
    echo "[FAIL] Docker Compose is not installed"
    exit 1
fi

# Check .env file
if [ ! -f .env ]; then
    echo "[FAIL] .env file not found"
    echo "       Run: cp .env.example .env"
    exit 1
else
    echo "[OK]   .env file exists"
fi

echo ""
echo "All prerequisites are met!"
echo ""
echo "To start with local MinIO storage:"
echo "  ${COMPOSE_CMD} --profile minio up -d --build"
echo ""
echo "To start with AWS S3 (set STORAGE_PROVIDER=s3 in .env first):"
echo "  ${COMPOSE_CMD} up -d --build"
echo ""
echo "Access the application at:"
echo "  Web UI:        http://localhost:4100"
echo "  API Docs:      http://localhost:8000/docs"
echo "  MinIO Console: http://localhost:9011"
echo ""
echo "See README.md for full configuration and production deployment instructions."
