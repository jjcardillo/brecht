#!/bin/bash
# Start Brecht and open it in the browser.
cd "$(dirname "$0")"
PORT=${PORT:-8770}
(sleep 2 && open "http://localhost:$PORT") &
exec uv run uvicorn brecht.server:app --host 127.0.0.1 --port "$PORT"
