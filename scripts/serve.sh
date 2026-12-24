#!/usr/bin/env bash
# Runs a complete public copy in one container: its own mail server, the worker and the API.
set -euo pipefail
export API_HOST=0.0.0.0 API_PORT="${PORT:-8010}"

followup migrate
# `make live-reset` changes DEMO_RUN. An ordinary restart keeps everything.
[ -z "${DEMO_RUN:-}" ] || followup reset --yes --once "$DEMO_RUN"
followup load --start 2026-12-15T09:30:00 --seconds-per-day 60

# The host asks this script to stop, and it has to pass that on, or the old copy lives on beside the new one.
trap 'kill $(jobs -p) 2>/dev/null; wait; exit 0' TERM INT

followup mail-server & mail=$!
for _ in $(seq 100); do (exec 3<>/dev/tcp/127.0.0.1/2143) 2>/dev/null && (exec 3<>/dev/tcp/127.0.0.1/2144) 2>/dev/null && break; sleep 0.2; done
followup worker & worker=$!
followup api & api=$!

# Tells the two-week story the first time. On later starts it is already there, and this does nothing.
(sleep 8; followup demo --today || true) &

# If any part stops, stop everything, and the host starts a fresh container.
wait -n "$mail" "$worker" "$api" || true
echo "A part of the agent stopped, so the container is stopping too"
exit 1
