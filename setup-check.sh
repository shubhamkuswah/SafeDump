#!/bin/bash

echo "🛡️  RestoreDB - Setup Verification"
echo "=================================="
echo ""

# Check Docker
if ! command -v docker &> /dev/null; then
    echo "❌ Docker is not installed"
    exit 1
else
    echo "✅ Docker is installed"
fi

# Check Docker Compose
if ! command -v docker-compose &> /dev/null; then
    echo "❌ Docker Compose is not installed"
    exit 1
else
    echo "✅ Docker Compose is installed"
fi

# Check .env file
if [ ! -f .env ]; then
    echo "❌ .env file not found"
    echo "   Run: cp .env.example .env"
    exit 1
else
    echo "✅ .env file exists"
fi

echo ""
echo "✅ All prerequisites are met!"
echo ""
echo "To start the application, run:"
echo "  docker-compose up -d --build"
echo ""
echo "Access the application at:"
echo "  Frontend: http://localhost:4000"
echo "  API Docs: http://localhost:8000/docs"
echo "  MinIO:    http://localhost:9001"
echo ""
echo "For more information, see QUICKSTART.md"
