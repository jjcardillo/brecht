#!/bin/bash
# Start Brecht and open it in the browser.
cd "$(dirname "$0")"
PORT=${PORT:-8770}
(sleep 2 && open "http://localhost:$PORT") &
# Brecht's own Python first, so it starts with no internet; uv (told not to go online) only if that is missing.
if [ -x .venv/bin/uvicorn ]; then exec .venv/bin/uvicorn brecht.server:app --host 127.0.0.1 --port "$PORT"; fi
exec uv run --offline uvicorn brecht.server:app --host 127.0.0.1 --port "$PORT"
