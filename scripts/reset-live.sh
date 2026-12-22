#!/usr/bin/env bash
# Puts the public copy back to the start of the two-week story.
set -euo pipefail
cd "$(dirname "$0")/.."
railway variable set "DEMO_RUN=$(date +%s)" --service app > /dev/null
echo "Restarting. Open the page again in about two minutes."
