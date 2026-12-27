#!/usr/bin/env bash
set -euo pipefail

echo "[CBE-QA] Waiting for PostgreSQL database..."
python - <<'PY'
import os, socket, time
from urllib.parse import urlparse

db_url = os.environ.get("DATABASE_URL", "").strip()
host = os.environ.get("POSTGRES_HOST", "db")
port = int(os.environ.get("POSTGRES_PORT", "5432"))

if db_url:
    parsed = urlparse(db_url)
    if parsed.hostname:
        host = parsed.hostname
    if parsed.port:
        port = parsed.port

for attempt in range(1, 46):
    try:
        with socket.create_connection((host, port), timeout=2):
            print(f"[CBE-QA] PostgreSQL reachable at {host}:{port}")
            break
    except OSError:
        print(f"[CBE-QA] Waiting for {host}:{port} (attempt {attempt}/45)...")
        time.sleep(2)
else:
    raise SystemExit(f"[CBE-QA] ERROR: PostgreSQL not reachable at {host}:{port}")
PY

echo "[CBE-QA] Running Django migrations..."
python manage.py migrate --noinput --settings=tcms.settings.render

echo "[CBE-QA] Syncing 5 strict CBE Roles & bootstrap accounts..."
python manage.py render_bootstrap --settings=tcms.settings.render

echo "[CBE-QA] Refreshing static assets..."
python manage.py collectstatic --noinput --settings=tcms.settings.render

echo "[CBE-QA] Starting Gunicorn application server..."
exec gunicorn tcms.wsgi:application \
    --bind 0.0.0.0:8000 \
    --workers "${GUNICORN_WORKERS:-4}" \
    --threads "${GUNICORN_THREADS:-4}" \
    --timeout "${GUNICORN_TIMEOUT:-120}" \
    --access-logfile - \
    --error-logfile -
