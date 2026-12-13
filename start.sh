#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

MODE="${1:-dev}"

if ! command -v node >/dev/null 2>&1; then
  echo "Error: Node.js is required (>= 20)." >&2
  exit 1
fi

if ! command -v npm >/dev/null 2>&1; then
  echo "Error: npm is required." >&2
  exit 1
fi

if [ ! -f ".env" ] && [ -f ".env.example" ]; then
  echo "Creating .env from .env.example..."
  cp .env.example .env
fi

if [ ! -d "node_modules" ]; then
  echo "Installing frontend dependencies..."
  npm install
fi

case "$MODE" in
  dev)
    echo "Starting MCP Nexus frontend in development mode..."
    exec npm run dev -- --host
    ;;
  prod|preview)
    echo "Building MCP Nexus frontend for production..."
    npm run build
    echo "Starting production preview server..."
    exec npm run preview -- --host
    ;;
  build)
    echo "Running frontend typecheck, lint, tests, and production build..."
    npm run typecheck
    npm run lint
    npm run test
    npm run build
    echo "Frontend verification complete."
    ;;
  backend)
    echo "Starting MCP Nexus FastAPI backend (with MongoDB config from backend/.env)..."
    cd "$ROOT_DIR/backend"
    [ ! -f ".env" ] && [ -f ".env.example" ] && cp .env.example .env
    exec uv run uvicorn app.main:app --reload --port 8000
    ;;
  docker)
    [ ! -f "$ROOT_DIR/backend/.env" ] && [ -f "$ROOT_DIR/backend/.env.example" ] && cp "$ROOT_DIR/backend/.env.example" "$ROOT_DIR/backend/.env"
    echo "Starting full stack (Redis, FastAPI, Celery Worker & Beat -> configured MongoDB + Pinecone)..."
    exec docker compose up --build
    ;;
  *)
    echo "Usage: ./start.sh [dev|prod|preview|build|backend|docker]"
    exit 1
    ;;
esac
