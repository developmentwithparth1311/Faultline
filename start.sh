#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

echo "==> Starting demo shop stack (Docker Compose)..."
docker compose -f shop/docker-compose.yml up -d --build --wait

if [ ! -d ".venv" ]; then
  echo "==> Creating Python virtual environment (.venv)..."
  if command -v python3.11 >/dev/null 2>&1; then
    python3.11 -m venv .venv
  else
    python3 -m venv .venv
  fi
  .venv/bin/pip install --upgrade pip >/dev/null
  .venv/bin/pip install -r controller/requirements.txt
fi

if [ ! -d "dashboard/node_modules" ]; then
  echo "==> Installing dashboard dependencies..."
  (cd dashboard && npm install)
fi

cleanup() {
  echo ""
  echo "==> Shutting down Faultline controller and dashboard..."
  kill "${CTRL_PID:-}" "${UI_PID:-}" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "==> Starting Faultline controller on http://localhost:8000 ..."
.venv/bin/uvicorn controller.main:app --port 8000 &
CTRL_PID=$!

echo "==> Starting Faultline dashboard on http://localhost:5173 ..."
(cd dashboard && npm run dev) &
UI_PID=$!

echo ""
echo "Faultline is running:"
echo "  Dashboard:  http://localhost:5173"
echo "  Controller: http://localhost:8000"
echo "  Shop GW:    http://localhost:8100"
echo "Press Ctrl+C to stop."

wait
