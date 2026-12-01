#!/bin/sh
# Run the gateway on loopback and the web app on Render's public port; exit if either stops.
set -e
export HOUSEHOLD_ALLOWED_ORIGIN="${HOUSEHOLD_ALLOWED_ORIGIN:-$RENDER_EXTERNAL_URL}"
mkdir -p "$(dirname "$HOUSEHOLD_DB_PATH")"
python -m uvicorn gateway.app:app --host 127.0.0.1 --port 8000 --no-access-log --proxy-headers &
gateway=$!
cd web
node node_modules/next/dist/bin/next start --hostname 0.0.0.0 --port "${PORT:-10000}" &
web=$!
trap 'kill $gateway $web 2>/dev/null' TERM INT
while kill -0 $gateway 2>/dev/null && kill -0 $web 2>/dev/null; do sleep 2; done
kill $gateway $web 2>/dev/null || true
exit 1
