#!/usr/bin/env bash
# Runs every part of the agent in one terminal. Ctrl+C stops them all.
set -euo pipefail
cd "$(dirname "$0")/../backend"

parts=()
stop() {
  trap - EXIT INT TERM
  for part in "${parts[@]:-}"; do [ -n "$part" ] && kill "$part" 2>/dev/null || true; done
  wait 2>/dev/null || true
}
trap stop EXIT INT TERM

if grep -qE '^AGENT_MAIL__TLS=false' ../.env; then
  uv run followup mail-server & parts+=($!)
  for _ in $(seq 50); do nc -z 127.0.0.1 2143 2>/dev/null && nc -z 127.0.0.1 2144 2>/dev/null && nc -z 127.0.0.1 2525 2>/dev/null && break; sleep 0.2; done
fi
uv run followup api & parts+=($!)
uv run followup worker & parts+=($!)

for _ in $(seq 50); do curl -sf http://localhost:8010/api/health > /dev/null && break; sleep 0.2; done
echo
echo "  Open http://localhost:8010"
echo "  Play the customers from another terminal: cd backend && uv run followup customers reply"
echo
wait
