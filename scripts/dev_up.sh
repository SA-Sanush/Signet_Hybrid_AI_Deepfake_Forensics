#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PIDS=()

cleanup() {
  echo ""
  echo "Shutting down Signet services..."
  for pid in "${PIDS[@]:-}"; do
    if kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null || true
    fi
  done
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "[1/4] Starting local Hardhat node on 127.0.0.1:8545..."
(cd "$ROOT_DIR/contracts" && CI=true npx hardhat node >/tmp/signet-hardhat.log 2>&1) &
PIDS+=($!)

for _ in $(seq 1 30); do
  if python3 -c "import socket; s=socket.socket(); s.connect(('127.0.0.1', 8545)); s.close()" 2>/dev/null; then
    break
  fi
  sleep 0.5
done

echo "[2/4] Deploying SignetRegistry.sol to localhost..."
(cd "$ROOT_DIR/contracts" && CI=true npx hardhat run scripts/deploy.ts --network localhost)

echo "[3/4] Starting FastAPI backend on 127.0.0.1:8000 (SIGNET_ML_MODE=${SIGNET_ML_MODE:-light})..."
(
  cd "$ROOT_DIR/backend"
  SIGNET_ENV=dev \
  SIGNET_RPC_URL="http://127.0.0.1:8545" \
  SIGNET_ML_MODE="${SIGNET_ML_MODE:-light}" \
  .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 >/tmp/signet-backend.log 2>&1
) &
PIDS+=($!)

echo "[4/4] Starting Vite React Forensic Studio on http://localhost:5173..."
(cd "$ROOT_DIR/frontend" && npm run dev) &
PIDS+=($!)

echo ""
echo "Signet is running:"
echo "  Frontend : http://localhost:5173"
echo "  Backend  : http://127.0.0.1:8000/docs"
echo "  Hardhat  : http://127.0.0.1:8545"
echo "Press Ctrl+C to stop all services."

wait
