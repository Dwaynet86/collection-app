#!/bin/sh
# Wait for Postgres, apply the schema (safe to repeat: it only creates what's missing), create the first admin if asked,
# then start the web server.
set -e

# An image built without background removal must not offer it.
if [ -f /etc/collection-no-bg ]; then export BACKGROUND_REMOVAL=0; fi

python - <<'PY'
import sys, time
import psycopg
from app.config import Config

for attempt in range(60):
    try:
        psycopg.connect(Config.DATABASE_URL, connect_timeout=3).close()
        break
    except Exception as exc:                                   # noqa: BLE001
        print(f"Waiting for the database ({attempt + 1}/60): {exc}", flush=True)
        time.sleep(2)
else:
    sys.exit("The database never became reachable. Check DATABASE_URL.")
PY
python scripts/init_db.py
python scripts/bootstrap_admin.py || echo "Could not create the first admin (see above); the app will start anyway."

# One worker with several threads: the login throttle and the background-removal queue live in memory, so a single
# worker keeps both accurate (and uses far less RAM than one model copy per worker).
exec gunicorn run:app --bind "0.0.0.0:${PORT:-8000}" --workers "${WEB_WORKERS:-1}" --threads "${WEB_THREADS:-8}" \
    --timeout 120 --access-logfile - --forwarded-allow-ips "*"
