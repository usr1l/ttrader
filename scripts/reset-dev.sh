#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
FRONTEND_PORT="${FRONTEND_PORT:-3000}"
BACKEND_PORT="${BACKEND_PORT:-8000}"

frontend_pid=""
backend_pid=""

kill_port() {
  local port="$1"
  local pids=""

  pids="$(lsof -tiTCP:"$port" -sTCP:LISTEN 2>/dev/null || true)"
  if [[ -z "$pids" ]]; then
    pids="$(lsof -tiTCP:"$port" 2>/dev/null || true)"
  fi

  if [[ -z "$pids" ]]; then
    return
  fi

  echo "Killing processes on port $port: $pids"
  # shellcheck disable=SC2086
  kill $pids 2>/dev/null || true
  sleep 1

  pids="$(lsof -tiTCP:"$port" 2>/dev/null || true)"
  if [[ -n "$pids" ]]; then
    echo "Force killing remaining processes on port $port: $pids"
    # shellcheck disable=SC2086
    kill -9 $pids 2>/dev/null || true
  fi
}

cleanup() {
  if [[ -n "$frontend_pid" ]]; then
    kill "$frontend_pid" 2>/dev/null || true
  fi

  if [[ -n "$backend_pid" ]]; then
    kill "$backend_pid" 2>/dev/null || true
  fi

  kill_port "$FRONTEND_PORT"
  kill_port "$BACKEND_PORT"
}

if [[ ! -f "$HOME/.nvm/nvm.sh" ]]; then
  echo "Missing ~/.nvm/nvm.sh" >&2
  exit 1
fi

if [[ ! -x "$ROOT_DIR/backend/.venv/bin/python" ]]; then
  echo "Missing backend virtualenv at $ROOT_DIR/backend/.venv" >&2
  exit 1
fi

if [[ ! -d "$ROOT_DIR/frontend/node_modules" ]]; then
  echo "Missing frontend/node_modules. Run npm install in frontend first." >&2
  exit 1
fi

trap cleanup EXIT INT TERM

kill_port "$FRONTEND_PORT"
kill_port "$BACKEND_PORT"

echo "Starting backend on port $BACKEND_PORT"
(
  cd "$ROOT_DIR/backend"
  unset CORS_ORIGINS
  # Phase 2+ BERT models are cached locally (~/.cache/huggingface). Going offline
  # sidesteps the intermittent httpx-pool issue HF's downloader hits under
  # uvicorn. Flip HF_HUB_OFFLINE=0 if you need to pull new model versions.
  export HF_HUB_OFFLINE="${HF_HUB_OFFLINE:-1}"
  export TRANSFORMERS_OFFLINE="${TRANSFORMERS_OFFLINE:-1}"
  export HF_HUB_DISABLE_PROGRESS_BARS="${HF_HUB_DISABLE_PROGRESS_BARS:-1}"
  export TRANSFORMERS_VERBOSITY="${TRANSFORMERS_VERBOSITY:-error}"
  exec .venv/bin/python -m uvicorn app.main:app --reload --host 127.0.0.1 --port "$BACKEND_PORT"
) &
backend_pid=$!

echo "Starting frontend on port $FRONTEND_PORT"
(
  cd "$ROOT_DIR/frontend"
  # AGENTS.md requires loading nvm before npm commands.
  source "$HOME/.nvm/nvm.sh"
  unset VITE_API_BASE_URL
  exec npm run dev
) &
frontend_pid=$!

wait -n "$backend_pid" "$frontend_pid"
